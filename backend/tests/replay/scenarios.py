"""Structured fixture definitions for all 20 LangGraph replay regression scenarios."""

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
    {"id": "S13", "name": "Live LINE OA webhook valid X-Line-Signature HMAC-SHA256 accepted"},
    {"id": "S14", "name": "Live LINE OA webhook invalid/missing X-Line-Signature rejected (401)"},
    {"id": "S15", "name": "Valid EMVCo PromptPay MiniQR TLV + CRC-16 passes pre-filter and pays"},
    {"id": "S16", "name": "Tampered EMVCo MiniQR CRC-16 blocked locally at 0.00 THB"},
    {"id": "S17", "name": "Local UNIQUE(trans_ref) replay blocked before paid slip API call"},
    {"id": "S18", "name": "SlipProviderProtocol automatic failover from SlipOK to EasySlip v2"},
    {"id": "S19", "name": "Fernet-encrypted SessionPiiVault persists ciphertext & reloads on restart"},
    {"id": "S20", "name": "LINE OA image webhook downloads slip via Content API & replies Flex"},
]
