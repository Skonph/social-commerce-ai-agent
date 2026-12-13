"""LangGraph CustomerSessionState TypedDict."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class CustomerSessionState(TypedDict, total=False):
    session_id: str
    turn_id: str
    customer_id: str
    channel: str
    tiktok_handle: str
    line_user_id: Optional[str]
    raw_user_text: str
    masked_user_text: str
    intent: str
    active_sku_id: str
    cart: List[Dict[str, Any]]
    order_id: Optional[str]
    slip_payload: Optional[Dict[str, Any]]
    damage_photo_ref: Optional[str]
    tool_outputs: Dict[str, Any]
    citations: List[str]
    flex_messages: List[Dict[str, Any]]
    pdpa_diff: Dict[str, Any]
    budget_degraded: bool
    hitl_required: bool
    hitl_case_id: Optional[str]
    hitl_decision: Optional[Dict[str, Any]]
    assistant_reply: str
    visited_nodes: List[str]
    cost_thb: float
    gateway_audit_hash: str
    handoff_token: Optional[str]
