"""12-Scenario Automated LangGraph Replay Regression Suite."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

import pytest

from app.adapters.logistics_adapter import trigger_proactive_courier_delay
from app.adapters.slip_verifier import build_preset_slip_payload
from app.api.container import AppRuntime, create_runtime
from app.api.webhooks import _base_turn_input
from app.config import Settings
from app.graph.workflow import invoke_turn, resume_hitl_turn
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
