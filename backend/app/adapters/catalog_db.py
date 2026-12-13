"""Verified SKU catalog, skin/sizing fit matrices, competitor facts & verified buyer review queries."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from ..storage.sqlite_db import CommerceSQLiteStore


SKU_CATALOG: Dict[str, Dict[str, Any]] = {
    "SG-SERUM-30": {
        "sku_id": "SG-SERUM-30",
        "name_en": "SiamGlow Hydra-Barrier Serum 30ml",
        "name_th": "สยามโกลว์ ไฮดรา-แบริเออร์ เซรั่ม 30 มล.",
        "price_thb": Decimal("690.00"),
        "volume_ml": Decimal("30"),
        "volume_or_unit_label": "30 ml",
        "estimated_uses": 60,
        "key_actives": ["5% Panthenol (B5)", "Ceramide NP", "2% Ectoin"],
        "fragrance_free": True,
        "alcohol_free": True,
        "niacinamide_pct": Decimal("0"),
        "fit_notes": "Travel-friendly bottle; suited for dry, sensitive, and barrier-compromised skin. Less economical per ml than 50ml.",
        "honest_tradeoffs": [
            "60 uses (~1 month AM/PM); higher THB/ml (23.00 THB/ml) than 50ml Value Size.",
            "Rich dewy finish — very oily skin should use 2 drops in daytime.",
        ],
        "spec_id": "SPEC-SG-SERUM-30",
    },
    "SG-SERUM-50": {
        "sku_id": "SG-SERUM-50",
        "name_en": "SiamGlow Hydra-Barrier Serum Value 50ml",
        "name_th": "สยามโกลว์ ไฮดรา-แบริเออร์ เซรั่ม ขนาดคุ้มค่า 50 มล.",
        "price_thb": Decimal("990.00"),
        "volume_ml": Decimal("50"),
        "volume_or_unit_label": "50 ml",
        "estimated_uses": 105,
        "key_actives": ["5% Panthenol (B5)", "Ceramide NP", "2% Ectoin"],
        "fragrance_free": True,
        "alcohol_free": True,
        "niacinamide_pct": Decimal("0"),
        "fit_notes": "Best value daily bottle (105 uses, free shipping unlocked automatically at 990 THB). Zero fragrance, essential oils, or niacinamide.",
        "honest_tradeoffs": [
            "Higher upfront 990 THB price vs Brand X (490 THB / 15ml), but 51.9% lower cost per use (9.43 vs 19.60 THB/use).",
            "Pump bottle is glass (180g) — slightly heavy for carry-on travel vs 30ml.",
        ],
        "spec_id": "SPEC-SG-SERUM-50",
    },
    "SG-UV-40": {
        "sku_id": "SG-UV-40",
        "name_en": "SiamGlow Silky UV Fluid SPF50+ PA++++ 40ml",
        "name_th": "สยามโกลว์ ซิลกี้ ยูวี ฟลูอิด SPF50+ PA++++ 40 มล.",
        "price_thb": Decimal("490.00"),
        "volume_ml": Decimal("40"),
        "volume_or_unit_label": "40 ml",
        "estimated_uses": 50,
        "key_actives": ["Tinosorb S", "Uvinul A Plus", "0.5% Niacinamide"],
        "fragrance_free": True,
        "alcohol_free": True,
        "niacinamide_pct": Decimal("0.5"),
        "fit_notes": "Sweat-resistant Bangkok humidity formula; zero white cast for oily and combination skin.",
        "honest_tradeoffs": [
            "Contains 0.5% Niacinamide — if you have a known Niacinamide allergy/intolerance, patch test on jawline for 24h or use Hydra-Barrier Serum + physical shade instead.",
            "Not waterproof for 2-hour ocean swimming without reapplication every 80 mins.",
        ],
        "spec_id": "SPEC-SG-UV-40",
    },
    "SG-LINEN-UV": {
        "sku_id": "SG-LINEN-UV",
        "name_en": "SiamGlow UV Cooling Linen Overshirt",
        "name_th": "เสื้อเชิ้ตลินินกันยูวี ซีรีส์คูลลิ่ง (UPF 40+)",
        "price_thb": Decimal("890.00"),
        "volume_ml": None,
        "volume_or_unit_label": "1 garment (~90 wears)",
        "estimated_uses": 90,
        "key_actives": ["UPF 40+ 180gsm Belgian Linen-Cotton Weave", "Anti-fade vat dye"],
        "fragrance_free": True,
        "alcohol_free": True,
        "niacinamide_pct": Decimal("0"),
        "size_matrix": {
            "S": "Height 155-164cm, Weight 45-54kg, Chest 40in",
            "M": "Height 165-172cm, Weight 55-66kg, Chest 42in",
            "L": "Height 173-179cm, Weight 67-75kg, Chest 44in",
            "XL": "Height 176-186cm, Weight 75-88kg, Chest 46in",
        },
        "fit_notes": "Breathable weave tested in Bangkok scooter commutes. Wrinkles naturally unless steamed lightly.",
        "honest_tradeoffs": [
            "100% breathable linen blend creases slightly after folding.",
            "For relaxed oversized drape above 173cm / 70kg, size up to L or XL.",
        ],
        "spec_id": "SPEC-SG-LINEN-UV",
    },
}

COMPETITOR_BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "SG-SERUM-50": {
        "competitor_name": "Brand X Hydration Serum (15ml)",
        "price_thb": Decimal("490.00"),
        "volume_ml": Decimal("15"),
        "estimated_uses": 25,
        "notes": "Upfront price is 500 THB lower than 50ml (or 200 THB lower than 30ml), but only lasts 25 uses (19.60 THB/use) and contains synthetic fragrance.",
    },
    "SG-SERUM-30": {
        "competitor_name": "Brand X Hydration Serum (15ml)",
        "price_thb": Decimal("490.00"),
        "volume_ml": Decimal("15"),
        "estimated_uses": 25,
        "notes": "Brand X is 200 THB cheaper per bottle (490 vs 690 THB), but half the volume (15ml vs 30ml) and only 25 uses (19.60 THB/use vs SiamGlow 11.50 THB/use).",
    },
}


def detect_skus_in_query(query: str, default_sku: str = "SG-SERUM-50") -> List[str]:
    q = query.lower()
    detected: List[str] = []
    if "30ml" in q or "30 ml" in q or "30 มล" in q or "ขวดเล็ก" in q:
        detected.append("SG-SERUM-30")
    if "50ml" in q or "50 ml" in q or "50 มล" in q or "ขวดใหญ่" in q or "เซรั่ม" in q or "serum" in q:
        if "SG-SERUM-30" not in detected or "50" in q:
            detected.append("SG-SERUM-50")
    if "uv" in q or "กันแดด" in q or "spf" in q or "niacinamide" in q or "ไนอะซินาไมด์" in q or "แพ้" in q:
        if "SG-UV-40" not in detected:
            detected.append("SG-UV-40")
    if "linen" in q or "เสื้อ" in q or "overshirt" in q or "สูง" in q or "ไซส์" in q or "size" in q:
        if "SG-LINEN-UV" not in detected:
            detected.append("SG-LINEN-UV")
    if ("duo" in q or "เซต" in q or "set" in q or "bundle" in q or "โปรคู่" in q) and "SG-SERUM-50" in detected and "SG-UV-40" not in detected:
        detected.append("SG-UV-40")
    return detected or [default_sku]


def search_catalog_rag(query: str, active_sku_id: str = "SG-SERUM-50") -> List[Dict[str, Any]]:
    sku_ids = detect_skus_in_query(query, default_sku=active_sku_id)
    chunks: List[Dict[str, Any]] = []
    for idx, sid in enumerate(sku_ids):
        sku = SKU_CATALOG.get(sid)
        if not sku:
            continue
        lines = [
            f"[{sku['spec_id']}] {sku['name_en']} ({sku['name_th']}): Price {sku['price_thb']} THB, {sku['volume_or_unit_label']}, {sku['estimated_uses']} uses.",
            f"Actives: {', '.join(sku['key_actives'])}. Fragrance-free={sku['fragrance_free']}, Niacinamide={sku['niacinamide_pct']}%.",
            f"Fit Notes: {sku['fit_notes']}",
            f"Honest Trade-Offs: {' | '.join(sku['honest_tradeoffs'])}",
        ]
        if "size_matrix" in sku:
            lines.append(f"Size Matrix: {sku['size_matrix']}")
        chunks.append(
            {
                "doc_id": sku["spec_id"],
                "source": f"catalog://{sid}",
                "content": "\n".join(lines),
                "score": round(1.0 - idx * 0.05, 2),
                "sku_id": sid,
            }
        )
    return chunks


def summarize_verified_reviews(store: CommerceSQLiteStore, sku_id: str = "SG-SERUM-50", topic: str = "") -> Dict[str, Any]:
    reviews = store.list_reviews(sku_id=sku_id)
    if not reviews:
        reviews = store.list_reviews(sku_id="SG-SERUM-50")
    total = len(reviews)
    avg_rating = round(sum(r["rating"] for r in reviews) / total, 2) if total else 0.0
    pos_count = sum(1 for r in reviews if r["sentiment"] == "positive")
    positive_pct = round((pos_count / total) * 100.0, 1) if total else 0.0
    avg_weeks = round(sum((r["durability_weeks"] or 0) for r in reviews) / total, 1) if total else 0.0
    citations = [r["review_id"] for r in reviews[:4]]
    return {
        "sku_id": sku_id,
        "verified_reviews_count": total,
        "average_rating": avg_rating,
        "positive_sentiment_pct": positive_pct,
        "avg_durability_weeks": avg_weeks,
        "citations": citations,
        "highlights": [
            {
                "review_id": r["review_id"],
                "buyer_label": r["buyer_label"],
                "rating": r["rating"],
                "skin_type": r["skin_type"],
                "quote_th": r["quote_th"],
                "quote_en": r["quote_en"],
            }
            for r in reviews[:4]
        ],
    }
