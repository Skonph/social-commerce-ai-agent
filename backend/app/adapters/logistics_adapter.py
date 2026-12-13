"""Mock Flash/Kerry Logistics Tracker & Proactive Courier Delay Webhook Handler."""

from __future__ import annotations

from typing import Any, Dict

from ..storage.sqlite_db import CommerceSQLiteStore
from .line_adapter import build_delay_apology_flex, build_tracking_flex


def get_tracking_status(store: CommerceSQLiteStore, order_id: str = "ORD-SG-1002") -> Dict[str, Any]:
    order = store.get_order(order_id) or store.get_order("ORD-SG-1002")
    return {
        "order": order,
        "flex_card": build_tracking_flex(order),  # type: ignore[arg-type]
    }


def trigger_proactive_courier_delay(
    store: CommerceSQLiteStore,
    session_id: str,
    order_id: str = "ORD-SG-1002",
    delay_hours: int = 28,
) -> Dict[str, Any]:
    voucher_code = "SORRY100"
    updated = store.update_order(
        order_id,
        status="DELAYED",
        tracking_stage=f"Sorting Hub Weather Delay (+{delay_hours}h) — Escalated to Priority Dispatch",
        voucher_code=voucher_code,
    )
    if not updated:
        raise ValueError(f"Order {order_id} not found")

    flex_card = build_delay_apology_flex(updated, voucher_code=voucher_code, delay_hours=delay_hours)
    proactive_text = (
        f"แจ้งเตือนอัปเดตพัสดุล่วงหน้าค่ะ พัสดุ #{order_id} ({updated.get('courier')} {updated.get('tracking_no')}) "
        f"เกิดความล่าช้าที่ศูนย์คัดแยก +{delay_hours} ชม. ทางร้านเร่งประสานขนส่งให้แล้ว "
        f"และขอมอบโค้ดส่วนลดปลอบใจ `{voucher_code}` มูลค่า 100.00 บาท สำหรับออเดอร์ถัดไปแทนคำขออภัยนะคะ"
    )
    msg = store.append_message(
        session_id=session_id,
        channel="line_oa",
        role="assistant",
        content=proactive_text,
        flex_cards=[flex_card],
        citations=[f"LOGISTICS-{updated.get('tracking_no')}"],
        metadata={"proactive": True, "voucher_code": voucher_code, "delay_hours": delay_hours},
    )
    return {
        "order": updated,
        "voucher_code": voucher_code,
        "message": msg,
        "flex_card": flex_card,
    }
