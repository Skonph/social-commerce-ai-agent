"""Unit tests for SessionPiiVault PDPA redaction, CRM-only re-hydration & gateway cap fallback."""

from pathlib import Path

from app.config import Settings
from app.governance.gateway_client import ThaiAiGatewayClient
from app.governance.pii_vault import SessionPiiVault
from app.storage.sqlite_db import CommerceSQLiteStore


def test_pii_masking_and_crm_rehydration(tmp_path: Path) -> None:
    store = CommerceSQLiteStore(db_path=str(tmp_path / "pii_test.db"))
    vault = SessionPiiVault()
    raw = "จัดส่งที่ 99/12 ซอยสุขุมวิท 55 เขตวัฒนา กรุงเทพฯ 10110 โทร 081-234-5678 บัญชีคืนเงิน 123-4-56789-0 อีเมล nook@siam.th บัตร 1101700203451"
    masked, findings = vault.mask_and_capture("sess_pii_1", raw)

    assert "081-234-5678" not in masked
    assert "123-4-56789-0" not in masked
    assert "nook@siam.th" not in masked
    assert "99/12" not in masked
    assert len(findings) >= 4

    # Scrubbing for telemetry never leaks raw values
    scrubbed = vault.scrub_for_telemetry(f"debug {raw}", "sess_pii_1")
    assert "081-234-5678" not in scrubbed
    assert "123-4-56789-0" not in scrubbed

    # CRM write re-hydrates safely inside DB
    fields = vault.rehydrate_for_crm("sess_pii_1", "cust_demo_nook", "ORD-SG-1001", store)
    assert "thai_mobile" in fields
    assert "shipping_address" in fields
    crm_rows = store.list_crm_records(order_id="ORD-SG-1001")
    assert crm_rows[0]["rehydrated_data"]["thai_mobile"] == "081-234-5678"


def test_gateway_budget_cap_exhaustion_degrades(tmp_path: Path) -> None:
    settings = Settings(
        gateway_mode="embedded",
        db_path=str(tmp_path / "gw.db"),
        checkpoint_db_path=str(tmp_path / "ckpt.sqlite"),
        shop_daily_budget_thb=0.0,
    )
    store = CommerceSQLiteStore(db_path=settings.db_path, daily_cap_thb=0.0)
    vault = SessionPiiVault()
    client = ThaiAiGatewayClient(settings=settings, store=store, pii_vault=vault)

    res = client.screen_and_synthesize("sess_cap", "t1", "ราคาเซรั่ม 50ml เท่าไหร่คะ", "990.00 THB")
    assert res.budget_exhausted is True
    assert res.cost_thb == 0.0
    assert res.gateway_action == "QUOTA_EXCEEDED_DEGRADED"
