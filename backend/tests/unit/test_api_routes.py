"""FastAPI API endpoint smoke tests (webhooks, slip upload, delay alert, HITL resume, budget)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.console import create_console_router
from app.api.container import create_runtime
from app.api.webhooks import create_webhooks_router
from app.config import Settings


def _make_test_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        gateway_mode="embedded",
        db_path=str(tmp_path / "api_test.db"),
        checkpoint_db_path=str(tmp_path / "api_ckpt.sqlite"),
    )
    rt = create_runtime(cfg)
    app = FastAPI()
    app.include_router(create_webhooks_router(rt))
    app.include_router(create_console_router(rt))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return TestClient(app)


def test_full_api_presale_slip_delay_and_hitl_flow(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)
    assert client.get("/health").status_code == 200

    # 1. Create session
    sess_res = client.post("/api/sessions", json={"reset_orders": True})
    assert sess_res.status_code == 200
    sid = sess_res.json()["session"]["session_id"]

    # 2. TikTok comment -> DM -> LINE handoff
    tt_res = client.post("/api/webhooks/tiktok/comment", json={"session_id": sid, "comment_text": "สนใจค่ะ"})
    assert tt_res.status_code == 200
    token = tt_res.json()["handoff_token"]
    assert token

    ho_res = client.post(f"/api/sessions/{sid}/handoff", json={"handoff_token": token, "line_user_id": "U_line_api"})
    assert ho_res.status_code == 200
    assert ho_res.json()["session"]["active_channel"] == "line_oa"

    # 3. Slip upload preset
    slip_res = client.post(
        "/api/webhooks/line/slip",
        data={"session_id": sid, "order_id": "ORD-SG-1001", "preset_slip": "valid_990"},
    )
    assert slip_res.status_code == 200
    assert slip_res.json()["slip_verification"]["status"] == "PAID"

    # 4. Proactive courier delay
    delay_res = client.post("/api/webhooks/logistics/delay", json={"session_id": sid, "order_id": "ORD-SG-1002", "delay_hours": 28})
    assert delay_res.status_code == 200
    assert delay_res.json()["voucher_code"] == "SORRY100"

    # 5. Damaged photo + HITL resume
    dmg_res = client.post("/api/webhooks/line/damage-photo", data={"session_id": sid, "order_id": "ORD-SG-1003"})
    assert dmg_res.status_code == 200
    assert dmg_res.json()["hitl_paused"] is True

    dec_res = client.post(
        f"/api/hitl/{sid}/decision",
        json={"decision": "approve_replacement", "owner_note": "Verified cracked pump"},
    )
    assert dec_res.status_code == 200
    orders = {o["order_id"]: o["status"] for o in dec_res.json()["state"]["orders"]}
    assert orders["ORD-SG-1003"] == "REPLACEMENT_APPROVED"
