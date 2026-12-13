"""Thai bank slip verification unit tests (valid, underpaid, duplicate, fake)."""

from pathlib import Path

from app.adapters.slip_verifier import build_preset_slip_payload, verify_thai_bank_slip
from app.storage.sqlite_db import CommerceSQLiteStore


def test_slip_verification_states(tmp_path: Path) -> None:
    store = CommerceSQLiteStore(db_path=str(tmp_path / "slip_test.db"))
    sess = store.create_session(reset_orders=True)
    sid = sess["session_id"]
    cid = sess["customer_id"]

    # 1. Underpaid 590 vs 990 -> exact 400.00 THB shortfall
    under = verify_thai_bank_slip(
        store, sid, cid, build_preset_slip_payload("underpaid_590", "ORD-SG-1001"), order_id="ORD-SG-1001"
    )
    assert under.status == "UNDERPAID"
    assert under.shortfall_thb == "400.00"
    assert store.get_order("ORD-SG-1001")["status"] == "AWAITING_PAYMENT"

    # 2. Fake / tampered slip rejected
    fake = verify_thai_bank_slip(
        store, sid, cid, build_preset_slip_payload("fake_tampered", "ORD-SG-1001"), order_id="ORD-SG-1001"
    )
    assert fake.status == "INVALID_OR_FAKE"
    assert store.get_order("ORD-SG-1001")["status"] == "AWAITING_PAYMENT"

    # 3. Valid slip transitions order -> PAID
    valid_payload = build_preset_slip_payload("valid_990", "ORD-SG-1001")
    paid = verify_thai_bank_slip(store, sid, cid, valid_payload, order_id="ORD-SG-1001")
    assert paid.status == "PAID"
    assert store.get_order("ORD-SG-1001")["status"] == "PAID"

    # 4. Replaying the exact same trans_ref triggers DUPLICATE_SLIP_REF
    dup = verify_thai_bank_slip(store, sid, cid, valid_payload, order_id="ORD-SG-1001")
    assert dup.status == "DUPLICATE_SLIP_REF"
