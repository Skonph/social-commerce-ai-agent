"""LINE OA Flex Message builders for Product Value, Bundles, PromptPay QR, Receipts & Courier Alerts."""

from __future__ import annotations

from typing import Any, Dict

from ..schemas.channels import FlexMessagePayload
from ..schemas.commerce import BundleQuoteResult, SlipVerificationResult, UnitEconomicsResult


def build_product_value_flex(econ: UnitEconomicsResult) -> Dict[str, Any]:
    rows = [
        {"label": "Price / Pack", "value": f"{econ.price_thb} THB ({econ.volume_or_unit_label})"},
        {"label": "Cost per Use", "value": f"{econ.thb_per_use} THB/use ({econ.estimated_uses} uses)"},
    ]
    if econ.thb_per_ml:
        rows.append({"label": "Cost per ml", "value": f"{econ.thb_per_ml} THB/ml"})
    if econ.competitor_name:
        rows.append({"label": econ.competitor_name, "value": f"{econ.competitor_thb_per_use} THB/use (Save {econ.savings_per_use_pct}%)"})

    payload = FlexMessagePayload(
        card_type="product_value",
        alt_text=f"{econ.name_en} — {econ.thb_per_use} THB/use",
        title=econ.name_th,
        subtitle=econ.name_en,
        badges=["Deterministic Pricing", "Zero-LLM Math"],
        rows=rows,
        highlight_text=f"Only {econ.thb_per_use} THB per application",
        cta_label="Checkout / Upload Slip",
        cta_action="checkout_promptpay",
        raw_flex_json={"type": "bubble", "hero": econ.sku_id, "thb_per_use": econ.thb_per_use},
    )
    return payload.model_dump()


def build_bundle_quote_flex(quote: BundleQuoteResult) -> Dict[str, Any]:
    rows = [
        {"label": "Subtotal", "value": f"{quote.subtotal_thb} THB"},
        {"label": quote.discount_reason, "value": f"-{quote.discount_thb} THB"},
        {"label": "Shipping (Flash/Kerry)", "value": "FREE" if quote.free_shipping_applied else f"{quote.shipping_fee_thb} THB"},
        {"label": "Net Total", "value": f"{quote.total_thb} THB ({quote.blended_thb_per_use} THB/use)"},
    ]
    payload = FlexMessagePayload(
        card_type="bundle_quote",
        alt_text=f"Bundle Quote Total: {quote.total_thb} THB",
        title="ชุดสุดคุ้ม SiamGlow Bundle Quote",
        subtitle=f"{quote.total_estimated_uses} total verified applications",
        badges=["Free Shipping" if quote.free_shipping_applied else f"Add {quote.amount_to_free_shipping_thb} THB for Free Ship"],
        rows=rows,
        highlight_text=f"Net Payable: {quote.total_thb} THB",
        cta_label="Pay via PromptPay QR",
        cta_action="show_promptpay_qr",
        raw_flex_json={"type": "bubble", "total_thb": quote.total_thb, "items": quote.items},
    )
    return payload.model_dump()


def build_promptpay_qr_flex(order_id: str, total_thb: str) -> Dict[str, Any]:
    payload = FlexMessagePayload(
        card_type="promptpay_qr",
        alt_text=f"PromptPay QR {total_thb} THB for {order_id}",
        title="พร้อมเพย์ SiamGlow Studio",
        subtitle=f"Order #{order_id} • SiamGlow Studio Co., Ltd.",
        badges=["PromptPay ID: 0105566012345", "Auto Slip Verification"],
        rows=[
            {"label": "Amount Due", "value": f"{total_thb} THB"},
            {"label": "Receiver", "value": "SiamGlow Studio Co., Ltd."},
            {"label": "Next Step", "value": "Tap 'Upload Bank Slip' below"},
        ],
        highlight_text=f"Scan & Transfer Exactly {total_thb} THB",
        cta_label="Upload Valid Slip (990 THB)",
        cta_action="upload_valid_slip",
        raw_flex_json={"type": "bubble", "promptpay_target": "0105566012345", "amount_thb": total_thb},
    )
    return payload.model_dump()


def build_payment_receipt_flex(slip: SlipVerificationResult) -> Dict[str, Any]:
    payload = FlexMessagePayload(
        card_type="payment_receipt",
        alt_text=f"Payment Verified: {slip.order_id}",
        title=f"ชำระเงินสำเร็จ (PAID) #{slip.order_id}",
        subtitle=f"{slip.bank_name} • Ref: {slip.trans_ref}",
        badges=["Slip Verified", "PDPA CRM Encrypted" if slip.crm_rehydrated else "Audit Logged"],
        rows=[
            {"label": "Paid Amount", "value": f"{slip.extracted_amount_thb} THB"},
            {"label": "Receiver", "value": slip.receiver_name},
            {"label": "Order Status", "value": "PAID — Preparing Dispatch"},
        ],
        highlight_text="ขอบคุณค่ะ! ทางร้านกำลังจัดเตรียมพัสดุให้ภายในวันนี้",
        raw_flex_json={"type": "bubble", "status": "PAID", "trans_ref": slip.trans_ref},
    )
    return payload.model_dump()


def build_tracking_flex(order: Dict[str, Any]) -> Dict[str, Any]:
    payload = FlexMessagePayload(
        card_type="tracking_status",
        alt_text=f"Order Tracking {order['order_id']}: {order['status']}",
        title=f"สถานะพัสดุ #{order['order_id']}",
        subtitle=f"{order.get('courier') or 'Flash Express'} • {order.get('tracking_no') or 'Pending Label'}",
        badges=[order["status"]],
        rows=[
            {"label": "Items", "value": order["sku_summary"]},
            {"label": "Current Stage", "value": order.get("tracking_stage") or "Processing"},
            {"label": "Updated", "value": order["updated_at"][:19]},
        ],
        highlight_text=order.get("tracking_stage") or order["status"],
        raw_flex_json={"type": "bubble", "order_id": order["order_id"], "status": order["status"]},
    )
    return payload.model_dump()


def build_delay_apology_flex(order: Dict[str, Any], voucher_code: str, delay_hours: int) -> Dict[str, Any]:
    payload = FlexMessagePayload(
        card_type="delay_apology",
        alt_text=f"Proactive Delivery Update & Voucher {voucher_code}",
        title=f"ขออภัยพัสดุล่าช้า #{order['order_id']}",
        subtitle=f"แจ้งเตือนอัตโนมัติก่อนลูกค้าทัก • {order.get('courier')}",
        badges=["Proactive Retention Alert", f"Voucher: {voucher_code}"],
        rows=[
            {"label": "Tracking", "value": order.get("tracking_no") or "TH0123456789A"},
            {"label": "Delay Detected", "value": f"+{delay_hours} hrs at Sorting Hub"},
            {"label": "Apology Gift", "value": f"Code {voucher_code} (-100.00 THB next order)"},
        ],
        highlight_text=f"ใช้โค้ด {voucher_code} ลดทันที 100 บาทแทนคำขออภัยค่ะ",
        raw_flex_json={"type": "bubble", "voucher_code": voucher_code, "delay_hours": delay_hours},
    )
    return payload.model_dump()
