"""Deterministic Decimal calculator for unit economics, bundles, competitor math & free-shipping thresholds.

Strict FDE Invariant: LLM must NEVER compute prices, unit costs, discounts, or shipping gaps.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional

from ..schemas.commerce import BundleQuoteResult, UnitEconomicsResult
from .catalog_db import COMPETITOR_BENCHMARKS, SKU_CATALOG

TWO_DP = Decimal("0.01")
FREE_SHIPPING_THRESHOLD = Decimal("990.00")
STANDARD_SHIPPING_FEE = Decimal("45.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def calculate_unit_economics(sku_id: str, compare_competitor: bool = False) -> UnitEconomicsResult:
    sku = SKU_CATALOG.get(sku_id, SKU_CATALOG["SG-SERUM-50"])
    price: Decimal = sku["price_thb"]
    uses = int(sku["estimated_uses"])
    thb_per_use = _q2(price / Decimal(uses))
    volume_ml: Optional[Decimal] = sku.get("volume_ml")
    thb_per_ml = _q2(price / volume_ml) if volume_ml else None

    trace_parts = [f"{sku['sku_id']}: {price} THB / {uses} uses = {thb_per_use} THB/use"]
    if thb_per_ml is not None:
        trace_parts.append(f"{price} THB / {volume_ml} ml = {thb_per_ml} THB/ml")

    comp_name = None
    comp_price_str = None
    comp_per_use_str = None
    savings_pct_str = None

    if compare_competitor:
        comp = COMPETITOR_BENCHMARKS.get(sku["sku_id"], COMPETITOR_BENCHMARKS["SG-SERUM-50"])
        c_price: Decimal = comp["price_thb"]
        c_uses = int(comp["estimated_uses"])
        c_per_use = _q2(c_price / Decimal(c_uses))
        savings_pct = _q2(((c_per_use - thb_per_use) / c_per_use) * Decimal("100"))
        comp_name = comp["competitor_name"]
        comp_price_str = f"{_q2(c_price)}"
        comp_per_use_str = f"{c_per_use}"
        savings_pct_str = f"{savings_pct}"
        trace_parts.append(
            f"Competitor {comp_name}: {c_price} THB / {c_uses} uses = {c_per_use} THB/use -> Save {savings_pct}% per use"
        )

    return UnitEconomicsResult(
        sku_id=sku["sku_id"],
        name_en=sku["name_en"],
        name_th=sku["name_th"],
        price_thb=f"{_q2(price)}",
        volume_or_unit_label=sku["volume_or_unit_label"],
        estimated_uses=uses,
        thb_per_ml=f"{thb_per_ml}" if thb_per_ml is not None else None,
        thb_per_use=f"{thb_per_use}",
        competitor_name=comp_name,
        competitor_price_thb=comp_price_str,
        competitor_thb_per_use=comp_per_use_str,
        savings_per_use_pct=savings_pct_str,
        honest_tradeoffs=list(sku.get("honest_tradeoffs", [])),
        calculation_trace=" | ".join(trace_parts),
    )


def calculate_bundle_quote(items: List[Dict[str, int]], voucher_code: Optional[str] = None) -> BundleQuoteResult:
    if not items:
        items = [{"sku_id": "SG-SERUM-50", "quantity": 1}]

    resolved_items = []
    subtotal = Decimal("0.00")
    total_qty = 0
    total_uses = 0
    sku_set = set()

    for entry in items:
        sid = str(entry.get("sku_id", "SG-SERUM-50"))
        qty = max(1, int(entry.get("quantity", 1)))
        sku = SKU_CATALOG.get(sid, SKU_CATALOG["SG-SERUM-50"])
        line_total = _q2(sku["price_thb"] * Decimal(qty))
        subtotal += line_total
        total_qty += qty
        total_uses += int(sku["estimated_uses"]) * qty
        sku_set.add(sku["sku_id"])
        resolved_items.append(
            {
                "sku_id": sku["sku_id"],
                "name_en": sku["name_en"],
                "name_th": sku["name_th"],
                "quantity": qty,
                "unit_price_thb": f"{_q2(sku['price_thb'])}",
                "line_total_thb": f"{line_total}",
                "estimated_uses": int(sku["estimated_uses"]) * qty,
            }
        )

    discount = Decimal("0.00")
    discount_reason = "Standard single-item price"
    if ("SG-SERUM-50" in sku_set or "SG-SERUM-30" in sku_set) and "SG-UV-40" in sku_set:
        discount = Decimal("180.00")
        discount_reason = "Serum + Silky UV Duo Set (-180.00 THB)"
    elif total_qty >= 2:
        discount = _q2(subtotal * Decimal("0.12"))
        discount_reason = "Multi-Buy Value Tier (12% Off)"

    voucher_discount = Decimal("0.00")
    applied_voucher = voucher_code.strip().upper() if voucher_code else None
    if applied_voucher == "SORRY100":
        voucher_discount = Decimal("100.00")
    elif applied_voucher == "WELCOME50":
        voucher_discount = Decimal("50.00")

    net_before_shipping = max(Decimal("0.00"), _q2(subtotal - discount - voucher_discount))
    free_shipping = net_before_shipping >= FREE_SHIPPING_THRESHOLD
    shipping_fee = Decimal("0.00") if free_shipping else STANDARD_SHIPPING_FEE
    gap_to_free = Decimal("0.00") if free_shipping else _q2(FREE_SHIPPING_THRESHOLD - net_before_shipping)
    total = _q2(net_before_shipping + shipping_fee)
    blended_per_use = _q2(total / Decimal(max(1, total_uses)))

    trace = (
        f"Subtotal {subtotal} - BundleDiscount {discount} - Voucher {voucher_discount} "
        f"= Net {net_before_shipping} + Shipping {shipping_fee} = Total {total} THB "
        f"({blended_per_use} THB/use across {total_uses} uses)"
    )

    return BundleQuoteResult(
        items=resolved_items,
        subtotal_thb=f"{_q2(subtotal)}",
        discount_thb=f"{_q2(discount)}",
        discount_reason=discount_reason,
        voucher_discount_thb=f"{_q2(voucher_discount)}",
        voucher_code=applied_voucher if voucher_discount > 0 else None,
        shipping_fee_thb=f"{_q2(shipping_fee)}",
        free_shipping_applied=free_shipping,
        amount_to_free_shipping_thb=f"{_q2(gap_to_free)}",
        total_thb=f"{total}",
        total_estimated_uses=total_uses,
        blended_thb_per_use=f"{blended_per_use}",
        calculation_trace=trace,
    )
