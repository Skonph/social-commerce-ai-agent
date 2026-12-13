"""Commerce, deterministic pricing, slip verification, logistics, and HITL schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class QuoteItemIn(BaseModel):
    sku_id: str
    quantity: int = Field(default=1, ge=1)


class UnitEconomicsResult(BaseModel):
    sku_id: str
    name_en: str
    name_th: str
    price_thb: str
    volume_or_unit_label: str
    estimated_uses: int
    thb_per_ml: Optional[str] = None
    thb_per_use: str
    competitor_name: Optional[str] = None
    competitor_price_thb: Optional[str] = None
    competitor_thb_per_use: Optional[str] = None
    savings_per_use_pct: Optional[str] = None
    honest_tradeoffs: List[str] = Field(default_factory=list)
    calculation_trace: str


class BundleQuoteResult(BaseModel):
    items: List[Dict[str, Any]]
    subtotal_thb: str
    discount_thb: str
    discount_reason: str
    voucher_discount_thb: str = "0.00"
    voucher_code: Optional[str] = None
    shipping_fee_thb: str
    free_shipping_applied: bool
    amount_to_free_shipping_thb: str
    total_thb: str
    total_estimated_uses: int
    blended_thb_per_use: str
    calculation_trace: str


class SlipVerificationResult(BaseModel):
    status: Literal["PAID", "UNDERPAID", "DUPLICATE_SLIP_REF", "INVALID_OR_FAKE"]
    trans_ref: str
    order_id: str
    expected_amount_thb: str
    extracted_amount_thb: str
    shortfall_thb: str = "0.00"
    receiver_name: str
    bank_name: str
    timestamp_iso: str
    reason: str
    crm_rehydrated: bool = False
    rehydrated_fields: List[str] = Field(default_factory=list)


class OrderRecord(BaseModel):
    order_id: str
    customer_id: str
    sku_summary: str
    total_thb: str
    status: Literal[
        "AWAITING_PAYMENT",
        "PAID",
        "IN_TRANSIT",
        "DELAYED",
        "DELIVERED",
        "RETURN_PENDING_OWNER",
        "REFUND_APPROVED",
        "REPLACEMENT_APPROVED",
        "RETURN_REJECTED",
    ]
    courier: Optional[str] = None
    tracking_no: Optional[str] = None
    delivered_days_ago: Optional[int] = None
    voucher_code: Optional[str] = None
    updated_at: str


class HitlDecisionIn(BaseModel):
    decision: Literal["approve_refund", "approve_replacement", "reject"]
    owner_note: str = ""
    decided_by: str = "shop_owner_siamglow"
