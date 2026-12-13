"""Deterministic Thai Bank Slip Verifier (Valid, Underpaid, Duplicate Replay, Fake/Tampered)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from ..schemas.commerce import SlipVerificationResult
from ..storage.sqlite_db import CommerceSQLiteStore

EXPECTED_RECEIVER = "SiamGlow Studio Co., Ltd."
TWO_DP = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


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


def parse_uploaded_slip_bytes(raw_bytes: bytes, filename: str, order_id: str) -> Dict[str, Any]:
    """Extract slip fields from JSON payload, embedded text metadata, or filename cues in MVP demo."""
    text_probe = ""
    try:
        text_probe = raw_bytes.decode("utf-8", errors="ignore").strip()
        if text_probe.startswith("{"):
            parsed = json.loads(text_probe)
            parsed.setdefault("order_id", order_id)
            parsed.setdefault("receiver_name", EXPECTED_RECEIVER)
            parsed.setdefault("bank_name", "PromptPay Slip")
            parsed.setdefault("timestamp_iso", datetime.now(timezone.utc).isoformat())
            parsed.setdefault("qr_signature_valid", True)
            return parsed
    except Exception:
        pass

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

    # For replay simulation convenience, ensure preset duplicate ref exists before checking replay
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
