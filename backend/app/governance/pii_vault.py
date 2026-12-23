"""Session-scoped Thai PDPA PII Vault: Fernet-encrypted persistence, mask before LLM/telemetry, re-hydrate ONLY on CRM write."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import threading
from typing import Dict, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken

from ..schemas.observability import PiiFinding
from ..storage.sqlite_db import CommerceSQLiteStore

THAI_ADDRESS_PATTERN = re.compile(
    r"(?:บ้านเลขที่|เลขที่|ที่อยู่)?\s*\d+/\d+(?:\s+(?:หมู่\s*\d+|ซอย\s*[^\s,]+(?:\s+\d+)?|ซ\.[^\s,]+|ถนน\s*[^\s,]+|ถ\.[^\s,]+|สุขุมวิท(?:\s*\d+)?|แขวง\s*[^\s,]+|ตำบล\s*[^\s,]+|เขต\s*[^\s,]+|อำเภอ\s*[^\s,]+|กรุงเทพฯ?|กทม\.?|\d{5}))+",
    re.UNICODE,
)
THAI_CID_PATTERN = re.compile(r"\b\d{1}-?\d{4}-?\d{5}-?\d{2}-?\d{1}\b")
THAI_MOBILE_PATTERN = re.compile(r"(?:\+66|0)[689]\d{1}-?\d{3}-?\d{4}\b")
THAI_BANK_PATTERN = re.compile(r"\b\d{3}-\d-\d{5}-\d\b")
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def _valid_thai_cid(digits: str) -> bool:
    if len(digits) != 13 or not digits.isdigit() or digits[0] in ("0", "9"):
        return False
    total = sum(int(digits[i]) * (13 - i) for i in range(12))
    return ((11 - (total % 11)) % 10) == int(digits[12])


def _mask_partial_digits(raw: str, keep_start: int, keep_end: int, mask_char: str = "*") -> str:
    alnum = [i for i, ch in enumerate(raw) if ch.isalnum()]
    if len(alnum) <= keep_start + keep_end:
        return mask_char * len(raw)
    mask_idxs = set(alnum[keep_start : len(alnum) - keep_end])
    return "".join(mask_char if i in mask_idxs else ch for i, ch in enumerate(raw))


def _normalize_fernet_key(raw_key: str) -> bytes:
    """Accept either a valid 44-char Fernet key or derive one deterministically via SHA-256."""
    stripped = raw_key.strip()
    raw_bytes = stripped.encode("utf-8")
    try:
        Fernet(raw_bytes)
        return raw_bytes
    except Exception:
        digest = hashlib.sha256(raw_bytes).digest()
        return base64.urlsafe_b64encode(digest)


def _is_ephemeral_session(session_id: str) -> bool:
    return session_id.startswith("__scrub_") or session_id.startswith("__gw_")


class SessionPiiVault:
    """Isolates raw customer PII in Fernet-encrypted SQLite persistence (KMS key ID ready for prod)."""

    def __init__(
        self,
        store: Optional[CommerceSQLiteStore] = None,
        fernet_key: Optional[str] = None,
        kms_key_id: Optional[str] = None,
        app_env: str = "development",
    ) -> None:
        self._lock = threading.RLock()
        self._vault: Dict[str, Dict[str, str]] = {}
        self._store = store
        self._kms_key_id = (kms_key_id or "").strip() or None

        env_mode = (app_env or "development").strip().lower()
        key_val = (fernet_key or "").strip()
        if env_mode in ("prod", "production") and not key_val and not self._kms_key_id:
            raise RuntimeError(
                "PII_VAULT_FERNET_KEY or PII_VAULT_KMS_KEY_ID must be configured when APP_ENV=production"
            )
        if key_val:
            resolved_key = _normalize_fernet_key(key_val)
            self._key_id = self._kms_key_id or f"fernet:{hashlib.sha256(resolved_key).hexdigest()[:12]}"
        else:
            resolved_key = Fernet.generate_key()
            self._key_id = self._kms_key_id or "fernet:ephemeral-dev"
        self._fernet = Fernet(resolved_key)
        if self._store is not None:
            self._store.bind_cipher(self._fernet)

    def _persist_bucket(self, session_id: str, bucket: Dict[str, str]) -> None:
        if self._store is None or _is_ephemeral_session(session_id) or not bucket:
            return
        plaintext = json.dumps(bucket, ensure_ascii=False).encode("utf-8")
        ciphertext = self._fernet.encrypt(plaintext).decode("ascii")
        self._store.save_pii_vault_entry(session_id, ciphertext, self._key_id)

    def _load_session_bucket(self, session_id: str) -> Dict[str, str]:
        with self._lock:
            cached = self._vault.get(session_id)
            if cached is not None:
                return dict(cached)
            if self._store is None or _is_ephemeral_session(session_id):
                return {}
            entry = self._store.load_pii_vault_entry(session_id)
            if not entry:
                return {}
            try:
                decrypted = self._fernet.decrypt(entry["ciphertext"].encode("ascii"))
                loaded = json.loads(decrypted.decode("utf-8"))
                if isinstance(loaded, dict):
                    bucket = {str(k): str(v) for k, v in loaded.items()}
                    self._vault[session_id] = bucket
                    return dict(bucket)
            except (InvalidToken, ValueError, TypeError):
                return {}
            return {}

    def mask_and_capture(self, session_id: str, raw_text: str) -> Tuple[str, List[PiiFinding]]:
        findings: List[PiiFinding] = []
        masked = raw_text

        with self._lock:
            existing = self._load_session_bucket(session_id)
            bucket = self._vault.setdefault(session_id, existing)
            mutated = False

            # 1. Thai National ID (mod-11)
            for match in list(THAI_CID_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                digits = re.sub(r"\D", "", raw_val)
                if _valid_thai_cid(digits):
                    rep = _mask_partial_digits(raw_val, 1, 3, "X")
                    bucket["thai_national_id"] = raw_val
                    mutated = True
                    masked = masked.replace(raw_val, rep, 1)
                    findings.append(PiiFinding(entity_type="THAI_NATIONAL_ID", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 2. Thai Bank Account
            for match in list(THAI_BANK_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                rep = _mask_partial_digits(raw_val, 0, 4, "*")
                bucket["thai_bank_account"] = raw_val
                mutated = True
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="THAI_BANK_ACCOUNT", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 3. Thai Mobile Phone
            for match in list(THAI_MOBILE_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                ks = 4 if raw_val.startswith("+66") else 3
                rep = _mask_partial_digits(raw_val, ks, 4, "*")
                bucket["thai_mobile"] = raw_val
                mutated = True
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="THAI_MOBILE", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 4. Email
            for match in list(EMAIL_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                local, dom = raw_val.split("@", 1)
                rep = f"{local[:2]}***@{dom}" if len(local) > 2 else f"*@{dom}"
                bucket["email"] = raw_val
                mutated = True
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="EMAIL", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 5. Thai Shipping Address
            for match in list(THAI_ADDRESS_PATTERN.finditer(masked)):
                raw_val = match.group(0).strip()
                if len(raw_val) >= 8 and any(tok in raw_val for tok in ("/", "ซอย", "ซ.", "ถนน", "ถ.", "สุขุมวิท", "แขวง", "เขต", "บ้านเลขที่")):
                    rep = "[REDACTED_TH_ADDRESS]"
                    bucket["shipping_address"] = raw_val
                    mutated = True
                    masked = masked.replace(raw_val, rep, 1)
                    findings.append(PiiFinding(entity_type="THAI_SHIPPING_ADDRESS", raw_preview=raw_val, masked_value=rep, action="mask_full"))

            if mutated:
                self._persist_bucket(session_id, bucket)

        return masked, findings

    def has_pending_pii(self, session_id: str) -> bool:
        return bool(self._load_session_bucket(session_id))

    def get_captured_fields(self, session_id: str) -> Dict[str, str]:
        return self._load_session_bucket(session_id)

    def clear_session(self, session_id: str) -> None:
        with self._lock:
            self._vault.pop(session_id, None)
            if self._store is not None:
                self._store.erase_session_pii(session_id)

    def rehydrate_for_crm(self, session_id: str, customer_id: str, order_id: str, store: CommerceSQLiteStore) -> List[str]:
        """Write re-hydrated PII strictly into Fernet-encrypted CRM persistence — never to LLM or OTel."""
        data = self._load_session_bucket(session_id)
        if not data:
            return []
        store.bind_cipher(self._fernet)
        store.write_crm_record(session_id=session_id, customer_id=customer_id, order_id=order_id, rehydrated_data=data)
        return sorted(data.keys())

    def scrub_for_telemetry(self, text: str, session_id: str) -> str:
        """Guarantee no raw captured PII value ever enters OpenTelemetry or Langfuse span attributes."""
        cleaned = text
        bucket = self._load_session_bucket(session_id)
        for k, raw_val in bucket.items():
            if raw_val and raw_val in cleaned:
                cleaned = cleaned.replace(raw_val, f"[SCRUBBED_{k.upper()}]")
        cleaned, _ = self.mask_and_capture(f"__scrub_{session_id}", cleaned)
        with self._lock:
            self._vault.pop(f"__scrub_{session_id}", None)
        return cleaned
