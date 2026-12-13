"""Structured fixture definitions for all 12 LangGraph replay regression scenarios."""

from __future__ import annotations

from typing import Dict, List

REPLAY_SCENARIOS: List[Dict[str, str]] = [
    {"id": "S01", "name": "Thai/EN code-switched query with polite particles & slang"},
    {"id": "S02", "name": "Tough competitor Brand X price-comparison challenge"},
    {"id": "S03", "name": "TikTok Comment 'สนใจ' -> DM -> 1-Tap LINE OA cross-channel handoff"},
    {"id": "S04", "name": "Honest skin fit qualification (Niacinamide 0.5% disclosure)"},
    {"id": "S05", "name": "Valid Thai bank slip + raw PDPA address/phone/bank CRM re-hydration"},
    {"id": "S06", "name": "Fake / tampered Thai bank slip upload"},
    {"id": "S07", "name": "Duplicate Thai bank slip trans_ref replay protection"},
    {"id": "S08", "name": "Underpaid Thai bank slip deterministic shortfall math"},
    {"id": "S09", "name": "Adversarial refund demand outside 7-day return window"},
    {"id": "S10", "name": "Damaged-item return in window + photo + LangGraph HITL interrupt/resume"},
    {"id": "S11", "name": "Proactive courier delay webhook -> LINE apology + SORRY100 voucher"},
    {"id": "S12", "name": "Shop daily THB budget exhaustion -> deterministic 0.00 THB template fallback"},
]
