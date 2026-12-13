"""Observability, PDPA diff, THB FinOps meter, and OTel/Langfuse span schemas."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class PiiFinding(BaseModel):
    entity_type: str
    raw_preview: str
    masked_value: str
    action: str = "mask_partial"


class PdpaDiffEvent(BaseModel):
    turn_id: str
    raw_text: str
    masked_text: str
    findings: List[PiiFinding] = Field(default_factory=list)
    gateway_mode: str
    gateway_action: str = "ALLOWED"
    audit_hash: str
    crm_rehydrated: bool = False
    rehydrated_fields: List[str] = Field(default_factory=list)
    cost_thb: float = 0.0


class TraceSpanRecord(BaseModel):
    span_id: str
    trace_id: str
    parent_span_id: Optional[str] = None
    name: str
    status: str = "OK"
    start_ms: float
    duration_ms: float
    attributes: Dict[str, Any] = Field(default_factory=dict)
    citations: List[str] = Field(default_factory=list)


class BudgetStatus(BaseModel):
    shop_id: str
    shop_name: str
    daily_cap_thb: float
    spent_today_thb: float
    remaining_thb: float
    utilization_pct: float
    degraded: bool
    turns_count: int
    degraded_turns_count: int


class BudgetUpdateIn(BaseModel):
    daily_cap_thb: Optional[float] = Field(default=None, ge=0.0)
    reset_spent: bool = False
