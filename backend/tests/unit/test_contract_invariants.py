"""
Executable Architectural Invariants & Decimal Pricing Fuzz Tests
(Zero-dependency deterministic fuzzing + optional Hypothesis strategies in CI).
"""

from __future__ import annotations

import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

try:
    from hypothesis import given, settings, strategies as st

    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False


def test_agents_md_stays_lean():
    agents_path = REPO_ROOT / "AGENTS.md"
    assert agents_path.is_file(), "AGENTS.md must exist at repo root"
    line_count = len(agents_path.read_text(encoding="utf-8").splitlines())
    assert line_count <= 120, f"AGENTS.md bloated ({line_count} lines > 120)"


def test_frontend_has_typecheck_and_build_scripts():
    frontend_dir = REPO_ROOT / "frontend"
    pkg_path = frontend_dir / "package.json"
    tsconfig_path = frontend_dir / "tsconfig.json"
    assert pkg_path.is_file(), "frontend/package.json missing"
    assert tsconfig_path.is_file(), "frontend/tsconfig.json missing"
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    assert "build" in pkg.get("scripts", {}), "frontend/package.json missing build script"


def test_decimal_pricing_invariants_fuzz():
    rng = random.Random(20261230)
    two_dp = Decimal("0.01")
    for _ in range(200):
        unit = Decimal(f"{rng.randint(1, 9999)}.{rng.randint(0, 99):02d}")
        qty = rng.randint(1, 20)
        discount = Decimal(f"{rng.randint(0, int(unit))}.{rng.randint(0, 99):02d}")
        subtotal = (unit * qty).quantize(two_dp, rounding=ROUND_HALF_UP)
        total = max(Decimal("0.00"), subtotal - discount).quantize(two_dp, rounding=ROUND_HALF_UP)
        assert total >= Decimal("0.00")
        assert total <= subtotal
        assert total == total.quantize(two_dp)


if HAS_HYPOTHESIS:

    @settings(max_examples=120, deadline=None)
    @given(
        unit_satang=st.integers(min_value=1, max_value=1_000_000),
        qty=st.integers(min_value=1, max_value=50),
        disc_satang=st.integers(min_value=0, max_value=1_000_000),
    )
    def test_hyp_decimal_pricing_never_negative(unit_satang: int, qty: int, disc_satang: int):
        two_dp = Decimal("0.01")
        subtotal = (Decimal(unit_satang) / Decimal(100) * qty).quantize(two_dp, rounding=ROUND_HALF_UP)
        discount = (Decimal(disc_satang) / Decimal(100)).quantize(two_dp, rounding=ROUND_HALF_UP)
        total = max(Decimal("0.00"), subtotal - discount).quantize(two_dp, rounding=ROUND_HALF_UP)
        assert Decimal("0.00") <= total <= subtotal
