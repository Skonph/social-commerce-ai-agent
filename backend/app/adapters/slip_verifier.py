"""Deterministic Thai Bank Slip Verifier with EMVCo PromptPay MiniQR TLV + CRC-16 pre-filter & SlipProviderProtocol."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Protocol, Tuple

import httpx

from ..schemas.commerce import SlipVerificationResult
from ..storage.sqlite_db import CommerceSQLiteStore

EXPECTED_RECEIVER = "SiamGlow Studio Co., Ltd."
TWO_DP = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


# --- EMVCo PromptPay MiniQR TLV + CRC-16/CCITT-FALSE Pre-Filter (0.00 THB) ---

def crc16_ccitt_false(data: bytes) -> str:
    """Compute EMVCo standard CRC-16/CCITT-FALSE (poly=0x1021, init=0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _parse_tlv(payload: str) -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    idx = 0
    total = len(payload)
    while idx < total:
        if idx + 4 > total:
            raise ValueError("Truncated TLV header")
        tag = payload[idx : idx + 2]
        length_str = payload[idx + 2 : idx + 4]
        if not length_str.isdigit():
            raise ValueError(f"Non-numeric TLV length for tag {tag}: {length_str}")
        length = int(length_str)
        val_start = idx + 4
        val_end = val_start + length
        if val_end > total:
            raise ValueError(f"Truncated TLV value for tag {tag}")
        items.append((tag, payload[val_start:val_end]))
        idx = val_end
    return items


@dataclass
class MiniQrParseResult:
    valid: bool
    bank_code: str = ""
    trans_ref: str = ""
    country: str = ""
    crc_valid: bool = False
    error: str = ""


def build_promptpay_miniqr(bank_code: str, trans_ref: str, country: str = "TH") -> str:
    """Build a spec-valid EMVCo Thai bank slip MiniQR payload with verified CRC-16."""
    sub_fields = _tlv("00", "000001") + _tlv("01", bank_code) + _tlv("02", trans_ref)
    body = _tlv("00", sub_fields) + _tlv("51", country) + "6304"
    checksum = crc16_ccitt_false(body.encode("ascii"))
    return body + checksum


def parse_and_verify_miniqr(qr_payload: str) -> MiniQrParseResult:
    """Parse Thai slip MiniQR TLV structure and validate CRC-16 checksum at 0.00 THB."""
    raw = (qr_payload or "").strip()
    if len(raw) < 12 or "6304" not in raw:
        return MiniQrParseResult(valid=False, error="Missing EMVCo CRC tag 6304")
    crc_pos = raw.rfind("6304")
    if len(raw) < crc_pos + 8:
        return MiniQrParseResult(valid=False, error="Truncated CRC-16 trailer")
    body = raw[: crc_pos + 4]
    supplied_crc = raw[crc_pos + 4 : crc_pos + 8].upper()
    computed_crc = crc16_ccitt_false(body.encode("utf-8"))
    if supplied_crc != computed_crc:
        return MiniQrParseResult(
            valid=False,
            crc_valid=False,
            error=f"CRC-16 mismatch (supplied={supplied_crc}, computed={computed_crc})",
        )
    try:
        top = dict(_parse_tlv(raw))
    except ValueError as exc:
        return MiniQrParseResult(valid=False, crc_valid=True, error=f"Invalid TLV structure: {exc}")

    tag00 = top.get("00", "")
    if not tag00:
        return MiniQrParseResult(valid=False, crc_valid=True, error="Missing MiniQR tag 00")
    try:
        nested = dict(_parse_tlv(tag00))
    except ValueError as exc:
        return MiniQrParseResult(valid=False, crc_valid=True, error=f"Invalid nested tag 00 TLV: {exc}")

    bank_code = nested.get("01", "")
    trans_ref = nested.get("02", "")
    country = top.get("51", "")
    if not bank_code or not trans_ref:
        return MiniQrParseResult(
            valid=False,
            bank_code=bank_code,
            trans_ref=trans_ref,
            country=country,
            crc_valid=True,
            error="Missing bank_code (00.01) or trans_ref (00.02)",
        )
    return MiniQrParseResult(
        valid=True,
        bank_code=bank_code,
        trans_ref=trans_ref,
        country=country,
        crc_valid=True,
    )


# --- Provider-Agnostic Slip Verification Protocol (SlipOK primary, EasySlip v2 failover) ---

class SlipProviderProtocol(Protocol):
    provider_name: str

    def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
        ...


class SlipOKProvider:
    """Primary default Thai slip verification provider (best free/SMB tier economics)."""

    provider_name = "slipok"

    def __init__(
        self,
        branch_id: Optional[str] = None,
        api_key: Optional[str] = None,
        http_client: Optional[Any] = None,
        adapter_mode: str = "mock",
        app_env: str = "development",
    ) -> None:
        self.branch_id = (branch_id or "").strip()
        self.api_key = (api_key or "").strip()
        self._http_client = http_client
        self.adapter_mode = (adapter_mode or "mock").strip().lower()
        self.app_env = (app_env or "development").strip().lower()

    def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
        parsed = parse_and_verify_miniqr(qr_payload)
        if not self.branch_id or not self.api_key:
            if self.adapter_mode == "live" or self.app_env in ("prod", "production"):
                raise RuntimeError("SlipOK credentials (SLIPOK_BRANCH_ID, SLIPOK_API_KEY) must be configured in live/production mode")
            return {
                "trans_ref": parsed.trans_ref or f"SLIPOK-{uuid.uuid4().hex[:8].upper()}",
                "order_id": order_id,
                "amount_thb": expected_amount_thb,
                "receiver_name": EXPECTED_RECEIVER,
                "bank_name": f"Bank-{parsed.bank_code or '004'} (SlipOK mock)",
                "timestamp_iso": datetime.now(timezone.utc).isoformat(),
                "qr_signature_valid": parsed.valid,
            }
        url = f"https://api.slipok.com/api/line/apikey/{self.branch_id}"
        headers = {"x-authorization": self.api_key, "Content-Type": "application/json"}
        body = {"data": qr_payload, "log": True}
        client = self._http_client
        if client is not None:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = (resp.json() or {}).get("data") or {}
        else:
            with httpx.Client(timeout=10.0) as http:
                resp = http.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = (resp.json() or {}).get("data") or {}
        return {
            "trans_ref": str(data.get("transRef") or parsed.trans_ref),
            "order_id": order_id,
            "amount_thb": str(data.get("amount") or "0.00"),
            "receiver_name": str(((data.get("receiver") or {}).get("displayName")) or EXPECTED_RECEIVER),
            "bank_name": str(data.get("sendingBank") or "Thai Bank"),
            "timestamp_iso": str(data.get("transTimestamp") or datetime.now(timezone.utc).isoformat()),
            "qr_signature_valid": bool(data.get("success", True)),
        }


class EasySlipProvider:
    """Secondary/failover Thai slip verification provider (1-env-var switch to EasySlip v2)."""

    provider_name = "easyslip"

    def __init__(
        self,
        api_key: Optional[str] = None,
        http_client: Optional[Any] = None,
        adapter_mode: str = "mock",
        app_env: str = "development",
    ) -> None:
        self.api_key = (api_key or "").strip()
        self._http_client = http_client
        self.adapter_mode = (adapter_mode or "mock").strip().lower()
        self.app_env = (app_env or "development").strip().lower()

    def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
        parsed = parse_and_verify_miniqr(qr_payload)
        if not self.api_key:
            if self.adapter_mode == "live" or self.app_env in ("prod", "production"):
                raise RuntimeError("EasySlip credential (EASYSLIP_API_KEY) must be configured in live/production mode")
            return {
                "trans_ref": parsed.trans_ref or f"EASY-{uuid.uuid4().hex[:8].upper()}",
                "order_id": order_id,
                "amount_thb": expected_amount_thb,
                "receiver_name": EXPECTED_RECEIVER,
                "bank_name": f"Bank-{parsed.bank_code or '014'} (EasySlip mock)",
                "timestamp_iso": datetime.now(timezone.utc).isoformat(),
                "qr_signature_valid": parsed.valid,
            }
        url = "https://developer.easyslip.com/api/v1/verify"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        body = {"payload": qr_payload}
        client = self._http_client
        if client is not None:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = (resp.json() or {}).get("data") or {}
        else:
            with httpx.Client(timeout=10.0) as http:
                resp = http.post(url, headers=headers, json=body)
                resp.raise_for_status()
                data = (resp.json() or {}).get("data") or {}
        return {
            "trans_ref": str(data.get("transRef") or parsed.trans_ref),
            "order_id": order_id,
            "amount_thb": str(((data.get("amount") or {}).get("amount")) or "0.00"),
            "receiver_name": str((((data.get("receiver") or {}).get("account") or {}).get("name") or {}).get("en") or EXPECTED_RECEIVER),
            "bank_name": str((((data.get("sender") or {}).get("bank") or {}).get("short")) or "Thai Bank"),
            "timestamp_iso": str(data.get("date") or datetime.now(timezone.utc).isoformat()),
            "qr_signature_valid": True,
        }


class BedrockVisionFallbackProvider:
    """Offline/degraded fallback stub when MiniQR cannot be decoded from a blurry slip photo."""

    provider_name = "bedrock_vision_fallback"

    def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
        return {
            "trans_ref": f"BVFALLBACK-{uuid.uuid4().hex[:8].upper()}",
            "order_id": order_id,
            "amount_thb": "0.00",
            "receiver_name": "Manual Review Required",
            "bank_name": "Vision Fallback",
            "timestamp_iso": datetime.now(timezone.utc).isoformat(),
            "qr_signature_valid": False,
        }


def verify_slip_with_providers(
    store: CommerceSQLiteStore,
    session_id: str,
    customer_id: str,
    qr_payload: str,
    order_id: str = "ORD-SG-1001",
    primary_provider: Optional[SlipProviderProtocol] = None,
    failover_provider: Optional[SlipProviderProtocol] = None,
    rehydrated_fields: Optional[list[str]] = None,
) -> Tuple[SlipVerificationResult, Dict[str, Any]]:
    """Run 0.00 THB local MiniQR CRC-16 + UNIQUE(trans_ref) pre-filter before calling paid slip APIs."""
    order = store.get_order(order_id)
    expected_amount = f"{_q2(Decimal(order['total_thb']))}" if order else "990.00"

    # Stage 1: Local EMVCo MiniQR TLV + CRC-16 check (0.00 THB)
    parsed = parse_and_verify_miniqr(qr_payload)
    if not parsed.valid:
        return (
            SlipVerificationResult(
                status="INVALID_OR_FAKE",
                trans_ref=parsed.trans_ref or "INVALID-QR",
                order_id=order_id,
                expected_amount_thb=expected_amount,
                extracted_amount_thb="0.00",
                shortfall_thb=expected_amount,
                receiver_name="Unverified",
                bank_name=parsed.bank_code or "Unknown",
                timestamp_iso=datetime.now(timezone.utc).isoformat(),
                reason=f"MiniQR pre-filter rejected slip at 0.00 THB: {parsed.error}",
            ),
            {"provider_calls": 0, "saved_api_call": True, "provider_used": "local_miniqr_prefilter", "failover_triggered": False},
        )

    # Stage 2: Local UNIQUE(trans_ref) replay protection (0.00 THB)
    if store.has_slip_ref(parsed.trans_ref):
        return (
            SlipVerificationResult(
                status="DUPLICATE_SLIP_REF",
                trans_ref=parsed.trans_ref,
                order_id=order_id,
                expected_amount_thb=expected_amount,
                extracted_amount_thb="0.00",
                shortfall_thb=expected_amount,
                receiver_name="Duplicate",
                bank_name=parsed.bank_code or "Unknown",
                timestamp_iso=datetime.now(timezone.utc).isoformat(),
                reason=f"Duplicate trans_ref '{parsed.trans_ref}' blocked locally before paid API call.",
            ),
            {"provider_calls": 0, "saved_api_call": True, "provider_used": "local_trans_ref_dedup", "failover_triggered": False},
        )

    # Stage 3: Primary provider -> automatic failover
    primary = primary_provider or SlipOKProvider()
    secondary = failover_provider or EasySlipProvider()
    provider_used = primary.provider_name
    failover_triggered = False
    try:
        slip_payload = primary.verify_slip(qr_payload, order_id, expected_amount)
    except Exception:
        failover_triggered = True
        provider_used = secondary.provider_name
        slip_payload = secondary.verify_slip(qr_payload, order_id, expected_amount)

    # Stage 4: Deterministic Decimal check & DB state transition
    res = verify_thai_bank_slip(
        store=store,
        session_id=session_id,
        customer_id=customer_id,
        slip_payload=slip_payload,
        order_id=order_id,
        rehydrated_fields=rehydrated_fields,
    )
    return (
        res,
        {
            "provider_calls": 1,
            "saved_api_call": False,
            "provider_used": provider_used,
            "failover_triggered": failover_triggered,
        },
    )


def build_preset_slip_payload(preset: str, order_id: str = "ORD-SG-1001") -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if preset == "valid_990":
        return {
            "trans_ref": f"KBNK-{uuid.uuid4().hex[:8].upper()}",
            "order_id": order_id,
            "amount_thb": "990.00",
            "receiver_name": EXPECTED_RECEIVER,
            "bank_name": "KBank K PLUS",
            "timestamp_iso": now.isoformat(),
            "qr_signature_valid": True,
        }
    if preset == "underpaid_590":
        return {
            "trans_ref": f"SCB-{uuid.uuid4().hex[:8].upper()}",
            "order_id": order_id,
            "amount_thb": "590.00",
            "receiver_name": EXPECTED_RECEIVER,
            "bank_name": "SCB EASY",
            "timestamp_iso": now.isoformat(),
            "qr_signature_valid": True,
        }
    if preset == "duplicate_ref":
        return {
            "trans_ref": "KBNK-DUP-20261201-999",
            "order_id": order_id,
            "amount_thb": "990.00",
            "receiver_name": EXPECTED_RECEIVER,
            "bank_name": "KBank K PLUS",
            "timestamp_iso": now.isoformat(),
            "qr_signature_valid": True,
            "force_seed_duplicate": True,
        }
    if preset == "fake_tampered":
        return {
            "trans_ref": "FAKE-EDIT-00000",
            "order_id": order_id,
            "amount_thb": "990.00",
            "receiver_name": "Unknown Personal Account",
            "bank_name": "Unknown Slip",
            "timestamp_iso": (now - timedelta(days=3)).isoformat(),
            "qr_signature_valid": False,
        }
    return {
        "trans_ref": f"BBL-{uuid.uuid4().hex[:8].upper()}",
        "order_id": order_id,
        "amount_thb": "990.00",
        "receiver_name": EXPECTED_RECEIVER,
        "bank_name": "Bangkok Bank",
        "timestamp_iso": now.isoformat(),
        "qr_signature_valid": True,
    }


def parse_uploaded_slip_bytes(
    raw_bytes: bytes,
    filename: str,
    order_id: str,
    allow_demo_fallback: bool = True,
) -> Dict[str, Any]:
    """Extract slip fields from JSON payload, EMVCo MiniQR string, or (demo-only) filename cues.

    When `allow_demo_fallback=False` (live/production mode), unrecognized or raw binary image bytes
    strictly fail closed (`qr_signature_valid=False`, `amount_thb="0.00"`) — NEVER default to PAID.
    """
    text_probe = ""
    try:
        text_probe = raw_bytes.decode("utf-8", errors="ignore").strip()
        if text_probe.startswith("{"):
            parsed = json.loads(text_probe)
            parsed.setdefault("order_id", order_id)
            parsed.setdefault("receiver_name", EXPECTED_RECEIVER if allow_demo_fallback else "")
            parsed.setdefault("bank_name", "PromptPay Slip")
            parsed.setdefault("timestamp_iso", datetime.now(timezone.utc).isoformat())
            parsed.setdefault("qr_signature_valid", False)
            return parsed
        if text_probe.startswith("00") and "6304" in text_probe:
            mq = parse_and_verify_miniqr(text_probe)
            return {
                "trans_ref": mq.trans_ref or "INVALID-QR",
                "order_id": order_id,
                "amount_thb": "990.00" if (mq.valid and allow_demo_fallback) else "0.00",
                "receiver_name": EXPECTED_RECEIVER if (mq.valid and allow_demo_fallback) else "Invalid MiniQR",
                "bank_name": f"Bank-{mq.bank_code or '000'}",
                "timestamp_iso": datetime.now(timezone.utc).isoformat(),
                "qr_signature_valid": mq.valid,
                "miniqr_payload": text_probe,
            }
    except Exception:
        pass

    if not allow_demo_fallback:
        return {
            "trans_ref": "UNVERIFIED-IMAGE",
            "order_id": order_id,
            "amount_thb": "0.00",
            "receiver_name": "Unverified Image",
            "bank_name": "Unknown",
            "timestamp_iso": datetime.now(timezone.utc).isoformat(),
            "qr_signature_valid": False,
        }

    lower_name = (filename or "").lower() + " " + text_probe.lower()
    if "fake" in lower_name or "tamper" in lower_name:
        return build_preset_slip_payload("fake_tampered", order_id=order_id)
    if "dup" in lower_name or "replay" in lower_name:
        return build_preset_slip_payload("duplicate_ref", order_id=order_id)
    if "under" in lower_name or "590" in lower_name:
        return build_preset_slip_payload("underpaid_590", order_id=order_id)
    return build_preset_slip_payload("valid_990", order_id=order_id)


def verify_thai_bank_slip(
    store: CommerceSQLiteStore,
    session_id: str,
    customer_id: str,
    slip_payload: Dict[str, Any],
    order_id: Optional[str] = None,
    rehydrated_fields: Optional[list[str]] = None,
) -> SlipVerificationResult:
    target_order_id = order_id or str(slip_payload.get("order_id") or "ORD-SG-1001")
    order = store.get_order(target_order_id)
    expected_amount = _q2(Decimal(order["total_thb"])) if order else Decimal("990.00")

    trans_ref = str(slip_payload.get("trans_ref") or f"REF-{uuid.uuid4().hex[:8].upper()}")
    extracted_amount = _q2(Decimal(str(slip_payload.get("amount_thb") or "0.00")))
    receiver = str(slip_payload.get("receiver_name") or "")
    bank_name = str(slip_payload.get("bank_name") or "Thai Bank")
    timestamp_iso = str(slip_payload.get("timestamp_iso") or datetime.now(timezone.utc).isoformat())
    qr_valid = bool(slip_payload.get("qr_signature_valid", False))

    if slip_payload.get("force_seed_duplicate") and not store.has_slip_ref(trans_ref):
        store.record_verified_slip(trans_ref, "ORD-SG-PREV", customer_id, f"{expected_amount}", bank_name, EXPECTED_RECEIVER)

    # 1. Tamper / QR signature / Wrong Receiver Check
    if not qr_valid or receiver.strip() != EXPECTED_RECEIVER:
        return SlipVerificationResult(
            status="INVALID_OR_FAKE",
            trans_ref=trans_ref,
            order_id=target_order_id,
            expected_amount_thb=f"{expected_amount}",
            extracted_amount_thb=f"{extracted_amount}",
            shortfall_thb=f"{expected_amount}",
            receiver_name=receiver or "Mismatch",
            bank_name=bank_name,
            timestamp_iso=timestamp_iso,
            reason=f"Slip verification failed: invalid QR signature or receiver mismatch ('{receiver}' != '{EXPECTED_RECEIVER}').",
        )

    # 2. Timestamp Freshness (>24h old or >1h future rejected)
    try:
        slip_dt = datetime.fromisoformat(timestamp_iso.replace("Z", "+00:00"))
        if slip_dt.tzinfo is None:
            slip_dt = slip_dt.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - slip_dt
        if age > timedelta(hours=24) or age < timedelta(hours=-1):
            return SlipVerificationResult(
                status="INVALID_OR_FAKE",
                trans_ref=trans_ref,
                order_id=target_order_id,
                expected_amount_thb=f"{expected_amount}",
                extracted_amount_thb=f"{extracted_amount}",
                shortfall_thb=f"{expected_amount}",
                receiver_name=receiver,
                bank_name=bank_name,
                timestamp_iso=timestamp_iso,
                reason="Slip timestamp is outside valid 24-hour verification window.",
            )
    except ValueError:
        return SlipVerificationResult(
            status="INVALID_OR_FAKE",
            trans_ref=trans_ref,
            order_id=target_order_id,
            expected_amount_thb=f"{expected_amount}",
            extracted_amount_thb=f"{extracted_amount}",
            shortfall_thb=f"{expected_amount}",
            receiver_name=receiver,
            bank_name=bank_name,
            timestamp_iso=timestamp_iso,
            reason="Malformed slip timestamp.",
        )

    # 3. Duplicate Transaction Reference Replay Check
    if store.has_slip_ref(trans_ref):
        return SlipVerificationResult(
            status="DUPLICATE_SLIP_REF",
            trans_ref=trans_ref,
            order_id=target_order_id,
            expected_amount_thb=f"{expected_amount}",
            extracted_amount_thb=f"{extracted_amount}",
            shortfall_thb=f"{expected_amount}",
            receiver_name=receiver,
            bank_name=bank_name,
            timestamp_iso=timestamp_iso,
            reason=f"Duplicate bank slip blocked: transaction reference '{trans_ref}' was already redeemed.",
        )

    # 4. Exact Decimal Amount Check
    if extracted_amount < expected_amount:
        shortfall = _q2(expected_amount - extracted_amount)
        return SlipVerificationResult(
            status="UNDERPAID",
            trans_ref=trans_ref,
            order_id=target_order_id,
            expected_amount_thb=f"{expected_amount}",
            extracted_amount_thb=f"{extracted_amount}",
            shortfall_thb=f"{shortfall}",
            receiver_name=receiver,
            bank_name=bank_name,
            timestamp_iso=timestamp_iso,
            reason=f"Underpaid slip: received {extracted_amount} THB vs {expected_amount} THB required (shortfall {shortfall} THB).",
        )

    # Verified PAID
    store.record_verified_slip(trans_ref, target_order_id, customer_id, f"{extracted_amount}", bank_name, receiver)
    store.update_order(target_order_id, status="PAID", tracking_stage="Payment Verified — Packing for Flash Express")
    return SlipVerificationResult(
        status="PAID",
        trans_ref=trans_ref,
        order_id=target_order_id,
        expected_amount_thb=f"{expected_amount}",
        extracted_amount_thb=f"{extracted_amount}",
        shortfall_thb="0.00",
        receiver_name=receiver,
        bank_name=bank_name,
        timestamp_iso=timestamp_iso,
        reason=f"Payment verified ({extracted_amount} THB via {bank_name}, ref {trans_ref}). Order {target_order_id} is now PAID.",
        crm_rehydrated=bool(rehydrated_fields),
        rehydrated_fields=rehydrated_fields or [],
    )
