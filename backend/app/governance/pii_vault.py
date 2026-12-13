"""Session-scoped Thai PDPA PII Vault: mask before LLM/telemetry, re-hydrate ONLY on CRM write."""

from __future__ import annotations

import re
import threading
from typing import Dict, List, Optional, Tuple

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


class SessionPiiVault:
    """Keeps extracted raw customer PII isolated in backend memory for CRM-only re-hydration."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._vault: Dict[str, Dict[str, str]] = {}

    def mask_and_capture(self, session_id: str, raw_text: str) -> Tuple[str, List[PiiFinding]]:
        findings: List[PiiFinding] = []
        masked = raw_text

        with self._lock:
            bucket = self._vault.setdefault(session_id, {})

            # 1. Thai National ID (mod-11)
            for match in list(THAI_CID_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                digits = re.sub(r"\D", "", raw_val)
                if _valid_thai_cid(digits):
                    rep = _mask_partial_digits(raw_val, 1, 3, "X")
                    bucket["thai_national_id"] = raw_val
                    masked = masked.replace(raw_val, rep, 1)
                    findings.append(PiiFinding(entity_type="THAI_NATIONAL_ID", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 2. Thai Bank Account
            for match in list(THAI_BANK_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                rep = _mask_partial_digits(raw_val, 0, 4, "*")
                bucket["thai_bank_account"] = raw_val
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="THAI_BANK_ACCOUNT", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 3. Thai Mobile Phone
            for match in list(THAI_MOBILE_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                ks = 4 if raw_val.startswith("+66") else 3
                rep = _mask_partial_digits(raw_val, ks, 4, "*")
                bucket["thai_mobile"] = raw_val
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="THAI_MOBILE", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 4. Email
            for match in list(EMAIL_PATTERN.finditer(masked)):
                raw_val = match.group(0)
                local, dom = raw_val.split("@", 1)
                rep = f"{local[:2]}***@{dom}" if len(local) > 2 else f"*@{dom}"
                bucket["email"] = raw_val
                masked = masked.replace(raw_val, rep, 1)
                findings.append(PiiFinding(entity_type="EMAIL", raw_preview=raw_val, masked_value=rep, action="mask_partial"))

            # 5. Thai Shipping Address
            for match in list(THAI_ADDRESS_PATTERN.finditer(masked)):
                raw_val = match.group(0).strip()
                if len(raw_val) >= 8 and any(tok in raw_val for tok in ("/", "ซอย", "ซ.", "ถนน", "ถ.", "สุขุมวิท", "แขวง", "เขต", "บ้านเลขที่")):
                    rep = "[REDACTED_TH_ADDRESS]"
                    bucket["shipping_address"] = raw_val
                    masked = masked.replace(raw_val, rep, 1)
                    findings.append(PiiFinding(entity_type="THAI_SHIPPING_ADDRESS", raw_preview=raw_val, masked_value=rep, action="mask_full"))

        return masked, findings

    def has_pending_pii(self, session_id: str) -> bool:
        with self._lock:
            return bool(self._vault.get(session_id))

    def get_captured_fields(self, session_id: str) -> Dict[str, str]:
        with self._lock:
            return dict(self._vault.get(session_id, {}))

    def rehydrate_for_crm(self, session_id: str, customer_id: str, order_id: str, store: CommerceSQLiteStore) -> List[str]:
        """Write re-hydrated PII strictly into encrypted/local CRM persistence — never to LLM or OTel."""
        with self._lock:
            data = dict(self._vault.get(session_id, {}))
        if not data:
            return []
        store.write_crm_record(session_id=session_id, customer_id=customer_id, order_id=order_id, rehydrated_data=data)
        return sorted(data.keys())

    def scrub_for_telemetry(self, text: str, session_id: str) -> str:
        """Guarantee no raw captured PII value ever enters OpenTelemetry or Langfuse span attributes."""
        cleaned = text
        with self._lock:
            for k, raw_val in self._vault.get(session_id, {}).items():
                if raw_val and raw_val in cleaned:
                    cleaned = cleaned.replace(raw_val, f"[SCRUBBED_{k.upper()}]")
        # Also apply statutory regex scrubbing defensively
        cleaned, _ = self.mask_and_capture(f"__scrub_{session_id}", cleaned)
        with self._lock:
            self._vault.pop(f"__scrub_{session_id}", None)
        return cleaned
