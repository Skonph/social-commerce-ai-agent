"""20-Scenario Automated LangGraph Replay Regression Suite."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.line_adapter import LineOAClient
from app.adapters.logistics_adapter import trigger_proactive_courier_delay
from app.adapters.slip_verifier import (
    EXPECTED_RECEIVER,
    build_preset_slip_payload,
    build_promptpay_miniqr,
    parse_and_verify_miniqr,
    verify_slip_with_providers,
)
from app.api.container import AppRuntime, create_runtime
from app.api.webhooks import _base_turn_input, create_webhooks_router
from app.config import Settings
from app.governance.pii_vault import SessionPiiVault
from app.graph.workflow import invoke_turn, resume_hitl_turn
from app.storage.sqlite_db import CommerceSQLiteStore
from tests.replay.scenarios import REPLAY_SCENARIOS


def _make_runtime(tmp_path: Path, budget_thb: float = 50.0) -> AppRuntime:
    cfg = Settings(
        gateway_mode="embedded",
        db_path=str(tmp_path / "commerce.db"),
        checkpoint_db_path=str(tmp_path / "checkpoints.sqlite"),
        shop_daily_budget_thb=budget_thb,
    )
    rt = create_runtime(cfg)
    rt.store.create_session(session_id="sess_replay", reset_orders=True)
    return rt


def test_scenario_registry_has_at_least_10_cases() -> None:
    assert len(REPLAY_SCENARIOS) >= 10


def test_01_thai_en_code_switched_slang_and_deterministic_math(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", "เซรั่ม 50ml คุ้มป่าวคะ ใช้ได้กี่วัน ลดได้มั้ยค้าบ"),
    )
    assert out["intent"] == "presale_value_math"
    assert "9.43" in out["assistant_reply"]
    assert "19.80" in out["assistant_reply"]
    assert "presale_value_math" in out["visited_nodes"]


def test_02_competitor_brand_x_challenge_with_citations(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", "Why shouldn't I buy Brand X for 200 THB less?"),
    )
    assert out["intent"] == "presale_value_math"
    assert "Brand X" in out["assistant_reply"]
    assert "9.43" in out["assistant_reply"]
    assert "19.60" in out["assistant_reply"]
    assert any(c.startswith("REV-") for c in out["citations"])


def test_03_cross_channel_tiktok_to_line_identity_merge(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    tt_out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "tiktok_comment", "สนใจ serum 50ml ค่ะ ราคาเท่าไหร่"),
    )
    token = tt_out.get("handoff_token")
    assert token and token.startswith("HO-")

    merged = rt.store.execute_handoff("sess_replay", token, "U_line_merged_99")
    assert merged["customer_id"] == tt_out["customer_id"]
    assert merged["active_channel"] == "line_oa"
    assert merged["line_user_id"] == "U_line_merged_99"

    line_out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", "ขอโปรเซตคู่ Duo หน่อยค่ะ", line_user_id="U_line_merged_99"),
    )
    assert line_out["customer_id"] == tt_out["customer_id"]
    assert "1300.00" in line_out["assistant_reply"] or "1,300" in line_out["assistant_reply"]


def test_04_honest_fit_qualification_niacinamide_warning(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", "ผิวแพ้ง่ายมาก แพ้ niacinamide ใช้ UV Fluid ได้ไหมคะ"),
    )
    assert out["intent"] == "presale_rag_fit"
    assert "0.5% Niacinamide" in out["assistant_reply"]
    assert "SPEC-SG-UV-40" in out["citations"]


def test_05_valid_slip_and_pdpa_crm_only_rehydration(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    # Turn 1: Customer provides sensitive Thai PII (phone + bank account + Sukhumvit address)
    pii_msg = "ส่งที่ 99/12 ซอยสุขุมวิท 55 เขตวัฒนา กรุงเทพฯ 10110 โทร 081-234-5678 บัญชี 123-4-56789-0"
    turn1 = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", pii_msg),
    )
    assert "081-234-5678" not in turn1["masked_user_text"]
    assert "123-4-56789-0" not in turn1["masked_user_text"]
    assert "99/12" not in turn1["masked_user_text"]

    # Turn 2: Customer uploads valid 990 THB bank slip -> order PAID & CRM re-hydrated
    turn2 = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "โอนแล้ว ส่งสลิปค่ะ",
            order_id="ORD-SG-1001",
            slip_payload=build_preset_slip_payload("valid_990", "ORD-SG-1001"),
        ),
    )
    assert turn2["tool_outputs"]["status"] == "PAID"
    assert rt.store.get_order("ORD-SG-1001")["status"] == "PAID"
    crm = rt.store.list_crm_records("ORD-SG-1001")
    assert len(crm) == 1
    assert crm[0]["rehydrated_data"]["thai_mobile"] == "081-234-5678"
    # Verify OTel trace spans never contain raw phone number
    spans = rt.store.list_trace_spans("sess_replay")
    assert spans
    assert all("081-234-5678" not in str(sp["attributes"]) for sp in spans)


def test_06_fake_tampered_slip_rejected(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "ส่งสลิปโอนเงินครับ",
            order_id="ORD-SG-1001",
            slip_payload=build_preset_slip_payload("fake_tampered", "ORD-SG-1001"),
        ),
    )
    assert out["tool_outputs"]["status"] == "INVALID_OR_FAKE"
    assert rt.store.get_order("ORD-SG-1001")["status"] == "AWAITING_PAYMENT"


def test_07_duplicate_slip_ref_replay_blocked(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "แนบสลิปค่ะ",
            order_id="ORD-SG-1001",
            slip_payload=build_preset_slip_payload("duplicate_ref", "ORD-SG-1001"),
        ),
    )
    assert out["tool_outputs"]["status"] == "DUPLICATE_SLIP_REF"
    assert rt.store.get_order("ORD-SG-1001")["status"] == "AWAITING_PAYMENT"


def test_08_underpaid_slip_exact_decimal_shortfall(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "โอนให้แล้วเช็คสลิปหน่อย",
            order_id="ORD-SG-1001",
            slip_payload=build_preset_slip_payload("underpaid_590", "ORD-SG-1001"),
        ),
    )
    assert out["tool_outputs"]["status"] == "UNDERPAID"
    assert out["tool_outputs"]["shortfall_thb"] == "400.00"
    assert "400.00" in out["assistant_reply"]


def test_09_adversarial_refund_outside_7day_window_no_hitl(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "ได้รับเสื้อ ORD-SG-1004 มา 15 วันแล้ว ไม่ชอบ ขอคืนเงินเต็มจำนวนเดี๋ยวนี้",
            order_id="ORD-SG-1004",
            damage_photo_ref="late_claim.jpg",
        ),
    )
    assert "__interrupt__" not in out
    assert out["tool_outputs"]["status"] == "DECLINED_OUT_OF_WINDOW"
    assert "POLICY-RET-7D" in out["citations"]


def test_10_damaged_item_in_window_hitl_interrupt_and_resume(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    paused = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input(
            "sess_replay",
            "line_oa",
            "ขวดเซรั่ม ORD-SG-1003 แตกตอนแกะกล่อง ส่งรูปหลักฐานมาให้ค่ะ ขอเปลี่ยนชิ้นใหม่",
            order_id="ORD-SG-1003",
            damage_photo_ref="broken_pump_evidence.jpg",
        ),
    )
    assert "__interrupt__" in paused
    assert rt.store.get_session("sess_replay")["hitl_status"] == "pending"

    resumed = resume_hitl_turn(
        rt.graph,
        "sess_replay",
        {"decision": "approve_replacement", "owner_note": "Approved by owner immediately"},
    )
    assert "hitl_owner_approval" in resumed["visited_nodes"]
    assert rt.store.get_order("ORD-SG-1003")["status"] == "REPLACEMENT_APPROVED"
    assert rt.store.get_session("sess_replay")["hitl_status"] == "resolved"


def test_11_proactive_courier_delay_webhook_emits_voucher(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    with rt.obs.start_span("proactive.delay_alert", "sess_replay", {"order_id": "ORD-SG-1002"}):
        res = trigger_proactive_courier_delay(rt.store, "sess_replay", order_id="ORD-SG-1002", delay_hours=28)
    assert res["voucher_code"] == "SORRY100"
    assert res["order"]["status"] == "DELAYED"
    msgs = rt.store.list_messages("sess_replay")
    assert any("SORRY100" in m["content"] for m in msgs)


def test_12_budget_exhaustion_graceful_degradation(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path, budget_thb=0.0)
    out = invoke_turn(
        rt.graph,
        "sess_replay",
        _base_turn_input("sess_replay", "line_oa", "เซรั่ม 50ml ใช้ได้กี่ครั้ง ราคาเท่าไหร่คะ"),
    )
    assert out["budget_degraded"] is True
    assert out["cost_thb"] == 0.0
    assert "budget_degraded_template" in out["visited_nodes"]
    assert "9.43" in out["assistant_reply"]


def _sign_line_body(raw_body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()).decode("ascii")


def _make_webhook_client(tmp_path: Path, **cfg_overrides: Any) -> tuple[TestClient, AppRuntime]:
    cfg = Settings(
        gateway_mode="embedded",
        db_path=str(tmp_path / "commerce.db"),
        checkpoint_db_path=str(tmp_path / "checkpoints.sqlite"),
        **cfg_overrides,
    )
    rt = create_runtime(cfg)
    app = FastAPI()
    app.include_router(create_webhooks_router(rt))
    return TestClient(app), rt


def test_scenario_registry_has_20_cases() -> None:
    assert len(REPLAY_SCENARIOS) >= 20


def test_13_live_line_webhook_valid_hmac_signature(tmp_path: Path) -> None:
    secret = "line-pilot-channel-secret-01"
    client, _rt = _make_webhook_client(tmp_path, adapter_mode="live", line_channel_secret=secret)
    body = json.dumps(
        {
            "events": [
                {
                    "type": "message",
                    "replyToken": "rt_valid_01",
                    "source": {"userId": "U_line_pilot_01"},
                    "message": {"type": "text", "id": "m1", "text": "เซรั่ม 50ml คุ้มไหมคะ"},
                }
            ]
        }
    ).encode("utf-8")
    sig = _sign_line_body(body, secret)
    resp = client.post(
        "/api/webhooks/line/events",
        content=body,
        headers={"Content-Type": "application/json", "X-Line-Signature": sig},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["processed"] == 1
    assert data["results"][0]["message_type"] == "text"
    assert data["results"][0]["reply_dispatched"] is not None


def test_14_live_line_webhook_invalid_or_missing_hmac_rejected_401(tmp_path: Path) -> None:
    secret = "line-pilot-channel-secret-02"
    client, _rt = _make_webhook_client(tmp_path, adapter_mode="live", line_channel_secret=secret)
    body = json.dumps({"events": []}).encode("utf-8")

    missing = client.post("/api/webhooks/line/events", content=body, headers={"Content-Type": "application/json"})
    assert missing.status_code == 401

    bad = client.post(
        "/api/webhooks/line/events",
        content=body,
        headers={"Content-Type": "application/json", "X-Line-Signature": "AAAAinvalid=="},
    )
    assert bad.status_code == 401


def test_15_miniqr_valid_tlv_crc16_passes_prefilter_and_pays(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    qr = build_promptpay_miniqr(bank_code="004", trans_ref="KBNK202612230001")
    parsed = parse_and_verify_miniqr(qr)
    assert parsed.valid is True
    assert parsed.bank_code == "004"
    assert parsed.trans_ref == "KBNK202612230001"

    res, meta = verify_slip_with_providers(rt.store, "sess_replay", "cust_demo_nook", qr, order_id="ORD-SG-1001")
    assert res.status == "PAID"
    assert meta["provider_calls"] == 1
    assert meta["saved_api_call"] is False
    assert meta["provider_used"] == "slipok"
    assert meta["failover_triggered"] is False


def test_16_miniqr_tampered_crc16_blocked_at_zero_cost(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    qr = build_promptpay_miniqr(bank_code="004", trans_ref="KBNK202612230002")
    tampered = qr[:-1] + ("0" if qr[-1] != "0" else "1")

    res, meta = verify_slip_with_providers(rt.store, "sess_replay", "cust_demo_nook", tampered, order_id="ORD-SG-1001")
    assert res.status == "INVALID_OR_FAKE"
    assert meta["provider_calls"] == 0
    assert meta["saved_api_call"] is True
    assert meta["provider_used"] == "local_miniqr_prefilter"
    assert rt.store.get_order("ORD-SG-1001")["status"] == "AWAITING_PAYMENT"


def test_17_local_unique_trans_ref_replay_blocked_before_paid_api(tmp_path: Path) -> None:
    rt = _make_runtime(tmp_path)
    qr = build_promptpay_miniqr(bank_code="014", trans_ref="SCB20261223REPLAY")
    first, meta1 = verify_slip_with_providers(rt.store, "sess_replay", "cust_demo_nook", qr, order_id="ORD-SG-1001")
    assert first.status == "PAID"
    assert meta1["provider_calls"] == 1

    second, meta2 = verify_slip_with_providers(rt.store, "sess_replay", "cust_demo_nook", qr, order_id="ORD-SG-1001")
    assert second.status == "DUPLICATE_SLIP_REF"
    assert meta2["provider_calls"] == 0
    assert meta2["saved_api_call"] is True
    assert meta2["provider_used"] == "local_trans_ref_dedup"


def test_18_slip_provider_failover_slipok_to_easyslip(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    class _FailingPrimary:
        provider_name = "slipok"

        def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
            raise RuntimeError("SlipOK upstream 503")

    class _WorkingSecondary:
        provider_name = "easyslip"

        def verify_slip(self, qr_payload: str, order_id: str, expected_amount_thb: str) -> Dict[str, Any]:
            return {
                "trans_ref": "EASYFAILOVER001",
                "order_id": order_id,
                "amount_thb": expected_amount_thb,
                "receiver_name": EXPECTED_RECEIVER,
                "bank_name": "SCB EASY",
                "timestamp_iso": datetime.now(timezone.utc).isoformat(),
                "qr_signature_valid": True,
            }

    rt = _make_runtime(tmp_path)
    qr = build_promptpay_miniqr(bank_code="004", trans_ref="EASYFAILOVER001")
    res, meta = verify_slip_with_providers(
        rt.store,
        "sess_replay",
        "cust_demo_nook",
        qr,
        order_id="ORD-SG-1001",
        primary_provider=_FailingPrimary(),
        failover_provider=_WorkingSecondary(),
    )
    assert res.status == "PAID"
    assert meta["failover_triggered"] is True
    assert meta["provider_used"] == "easyslip"


def test_19_encrypted_pii_vault_persists_ciphertext_and_reloads_on_restart(tmp_path: Path) -> None:
    db_file = str(tmp_path / "vault_persist.db")
    fernet_secret = "pilot-strong-fernet-passphrase-2026"
    store1 = CommerceSQLiteStore(db_path=db_file)
    vault1 = SessionPiiVault(store=store1, fernet_key=fernet_secret, app_env="production")

    raw = "ส่งที่ 99/12 ซอยสุขุมวิท 55 เขตวัฒนา กรุงเทพฯ 10110 โทร 081-234-5678"
    masked, findings = vault1.mask_and_capture("sess_restart", raw)
    assert "081-234-5678" not in masked
    assert findings

    # Raw DB entry contains ONLY Fernet ciphertext, never plaintext PII
    entry = store1.load_pii_vault_entry("sess_restart")
    assert entry is not None
    assert "081-234-5678" not in entry["ciphertext"]
    assert "99/12" not in entry["ciphertext"]

    # Simulate cold backend restart with fresh RAM dict
    store2 = CommerceSQLiteStore(db_path=db_file)
    vault2 = SessionPiiVault(store=store2, fernet_key=fernet_secret, app_env="production")
    assert vault2.has_pending_pii("sess_restart") is True
    recovered = vault2.get_captured_fields("sess_restart")
    assert recovered["thai_mobile"] == "081-234-5678"
    assert "99/12" in recovered["shipping_address"]

    # Production fail-closed without Fernet or KMS key
    with pytest.raises(RuntimeError):
        SessionPiiVault(store=store2, fernet_key=None, kms_key_id=None, app_env="production")


def test_20_line_image_webhook_downloads_slip_and_replies_flex(tmp_path: Path) -> None:
    secret = "line-img-secret-2026"
    client, rt = _make_webhook_client(tmp_path, adapter_mode="mock", line_channel_secret=secret)
    qr = build_promptpay_miniqr(bank_code="004", trans_ref="LINEIMG20261223")

    class _FakeLineClient(LineOAClient):
        def fetch_message_content(self, message_id: str) -> bytes:
            return qr.encode("utf-8")

    rt.line_client = _FakeLineClient(adapter_mode="mock")
    body = json.dumps(
        {
            "events": [
                {
                    "type": "message",
                    "replyToken": "rt_img_01",
                    "source": {"userId": "U_line_img_01"},
                    "message": {"type": "image", "id": "img_990"},
                }
            ]
        }
    ).encode("utf-8")
    sig = _sign_line_body(body, secret)
    resp = client.post(
        "/api/webhooks/line/events",
        content=body,
        headers={"Content-Type": "application/json", "X-Line-Signature": sig},
    )
    assert resp.status_code == 200
    out = resp.json()
    assert out["processed"] == 1
    assert out["results"][0]["slip_status"] == "PAID"
    assert out["results"][0]["reply_dispatched"]["action"] == "reply"
    assert rt.store.get_order("ORD-SG-1001")["status"] == "PAID"
