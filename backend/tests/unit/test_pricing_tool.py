"""Deterministic Decimal pricing and bundle calculation unit tests."""

from app.adapters.pricing_tool import calculate_bundle_quote, calculate_unit_economics


def test_serum_50ml_unit_economics_and_competitor_math() -> None:
    econ = calculate_unit_economics("SG-SERUM-50", compare_competitor=True)
    assert econ.price_thb == "990.00"
    assert econ.thb_per_ml == "19.80"
    assert econ.thb_per_use == "9.43"
    assert econ.competitor_thb_per_use == "19.60"
    assert econ.savings_per_use_pct == "51.89"


def test_bundle_quote_duo_discount_and_free_shipping() -> None:
    quote = calculate_bundle_quote(
        [{"sku_id": "SG-SERUM-50", "quantity": 1}, {"sku_id": "SG-UV-40", "quantity": 1}]
    )
    assert quote.subtotal_thb == "1480.00"
    assert quote.discount_thb == "180.00"
    assert quote.free_shipping_applied is True
    assert quote.shipping_fee_thb == "0.00"
    assert quote.total_thb == "1300.00"
    assert quote.amount_to_free_shipping_thb == "0.00"


def test_single_30ml_below_free_shipping_threshold() -> None:
    quote = calculate_bundle_quote([{"sku_id": "SG-SERUM-30", "quantity": 1}])
    assert quote.subtotal_thb == "690.00"
    assert quote.free_shipping_applied is False
    assert quote.shipping_fee_thb == "45.00"
    assert quote.amount_to_free_shipping_thb == "300.00"
    assert quote.total_thb == "735.00"
