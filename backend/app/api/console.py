"""Console, SSE stream, HITL Owner Approval, Cross-Channel Handoff & Shop Budget endpoints."""

from __future__ import annotations

import asyncio
import hmac
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..graph.workflow import resume_hitl_turn
from ..schemas.channels import HandoffExecuteIn
from ..schemas.commerce import HitlDecisionIn
from ..schemas.observability import BudgetUpdateIn
from .container import AppRuntime


class SessionCreateIn(BaseModel):
    reset_orders: bool = True


PRESET_SCENARIOS: List[Dict[str, str]] = [
    {
        "id": "tiktok_handoff",
        "label": "1. TikTok 'สนใจ' → LINE Handoff",
        "description": "Comment-to-DM trigger + unified cross-channel handoff to LINE OA",
    },
    {
        "id": "bundle_math",
        "label": "2. Compare Bundle vs Brand X",
        "description": "Deterministic THB/use vs Brand X + Serum/UV Duo + honest reviews",
    },
    {
        "id": "pdpa_slip",
        "label": "3. PDPA Masking + Valid Slip",
        "description": "Sends raw Thai address/phone/bank + valid 990 THB bank slip",
    },
    {
        "id": "slip_edge",
        "label": "4. Underpaid & Fake Slip Guard",
        "description": "Tests 590 THB shortfall math + tampered slip rejection",
    },
    {
        "id": "proactive_delay",
        "label": "5. WISMO + Proactive Delay",
        "description": "Simulates Flash Express delay webhook emitting SORRY100 Flex card",
    },
    {
        "id": "hitl_damage",
        "label": "6. Damaged Item HITL Pause",
        "description": "Uploads damage photo on ORD-SG-1003 triggering LangGraph interrupt()",
    },
    {
        "id": "budget_degrade",
        "label": "7. Exhaust THB Cap Fallback",
        "description": "Sets daily THB cap to 0.00 to verify zero-cost deterministic degradation",
    },
]


def _require_console_admin(request: Request, runtime: AppRuntime) -> None:
    """Protect mutating console endpoints against BFLA in production and whenever key is configured."""
    expected = (runtime.settings.console_admin_key or "").strip()
    env_mode = (runtime.settings.app_env or "development").strip().lower()
    if env_mode in ("prod", "production") and not expected:
        raise HTTPException(status_code=503, detail="CONSOLE_ADMIN_KEY must be configured in production")
    if not expected:
        return
    provided = request.headers.get("X-Console-Admin-Key", "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Console-Admin-Key")


def create_console_router(runtime: AppRuntime) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["console"])

    @router.get("/presets")
    def get_presets() -> Dict[str, Any]:
        return {"presets": PRESET_SCENARIOS}

    @router.post("/sessions")
    def create_session(request: Request, body: SessionCreateIn | None = None) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        reset = body.reset_orders if body else True
        if reset:
            runtime.store.update_budget_config(daily_cap_thb=runtime.settings.shop_daily_budget_thb, reset_spent=True)
            runtime.gateway.sync_shop_budget_cap(runtime.settings.shop_daily_budget_thb)
        sess = runtime.store.create_session(reset_orders=reset)
        return _build_full_state(runtime, sess["session_id"])

    @router.get("/sessions/{session_id}/state")
    def get_session_state(session_id: str, request: Request) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        if not runtime.store.get_session(session_id):
            raise HTTPException(status_code=404, detail="Unknown session_id")
        return _build_full_state(runtime, session_id)

    @router.get("/sessions/{session_id}/stream")
    async def stream_session(session_id: str, request: Request) -> StreamingResponse:
        _require_console_admin(request, runtime)
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        return StreamingResponse(
            runtime.sse_bus.stream(session_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post("/sessions/{session_id}/handoff")
    async def execute_channel_handoff(session_id: str, body: HandoffExecuteIn, request: Request) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        try:
            sess = runtime.store.execute_handoff(session_id, body.handoff_token, body.line_user_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        runtime.store.append_message(
            session_id=sess["session_id"],
            channel="line_oa",
            role="system",
            content=(
                f"เชื่อมต่อประวัติจาก TikTok ({sess.get('tiktok_handle')}) มาที่ LINE OA สำเร็จแล้วค่ะ "
                f"(Unified Customer ID: {sess['customer_id']}) — ประวัติสินค้าและตะกร้าตามมาครบค่ะ"
            ),
            metadata={"handoff": True, "customer_id": sess["customer_id"]},
        )
        await runtime.sse_bus.publish(
            sess["session_id"],
            "channel_handoff",
            {"from": "tiktok_dm", "to": "line_oa", "customer_id": sess["customer_id"], "line_user_id": body.line_user_id},
        )
        return _build_full_state(runtime, sess["session_id"])

    @router.post("/hitl/{session_id}/decision")
    async def decide_hitl(session_id: str, body: HitlDecisionIn, request: Request) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Unknown session_id")
        if sess.get("hitl_status") != "pending":
            raise HTTPException(status_code=409, detail="No pending HITL interrupt for this session")

        result = await asyncio.to_thread(
            resume_hitl_turn,
            runtime.graph,
            session_id,
            body.model_dump(),
        )
        runtime.store.append_message(
            session_id=session_id,
            channel="line_oa",
            role="assistant",
            content=str(result.get("assistant_reply") or ""),
            citations=list(result.get("citations") or []),
            metadata={
                "hitl_resolved": True,
                "decision": body.decision,
                "owner_note": body.owner_note,
                "visited_nodes": result.get("visited_nodes") or [],
            },
        )
        await runtime.sse_bus.publish(
            session_id,
            "hitl_resolved",
            {"decision": body.decision, "owner_note": body.owner_note, "reply": result.get("assistant_reply")},
        )
        return {
            "session_id": session_id,
            "decision": body.decision,
            "result": result,
            "state": _build_full_state(runtime, session_id),
        }

    @router.get("/admin/shop-budget")
    def get_shop_budget(request: Request) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        return runtime.store.get_budget_status().model_dump()

    @router.post("/admin/shop-budget")
    async def update_shop_budget(body: BudgetUpdateIn, request: Request) -> Dict[str, Any]:
        _require_console_admin(request, runtime)
        budget = runtime.store.update_budget_config(
            daily_cap_thb=body.daily_cap_thb,
            reset_spent=body.reset_spent,
        )
        runtime.gateway.sync_shop_budget_cap(budget.daily_cap_thb)
        return budget.model_dump()

    return router


def _build_full_state(runtime: AppRuntime, session_id: str) -> Dict[str, Any]:
    sess = runtime.store.get_session(session_id) or runtime.store.ensure_session(session_id)
    return {
        "session": sess,
        "messages": runtime.store.list_messages(session_id),
        "orders": runtime.store.list_orders(sess["customer_id"]),
        "crm_records": runtime.store.list_crm_records(session_id=session_id),
        "pdpa_diffs": runtime.store.list_pdpa_diffs(session_id),
        "trace_spans": runtime.store.list_trace_spans(session_id),
        "return_case": runtime.store.get_return_case_for_session(session_id),
        "budget": runtime.store.get_budget_status().model_dump(),
        "gateway": {
            "mode": runtime.settings.gateway_mode,
            "live_reachable": runtime.gateway.is_live_reachable,
            "url": runtime.settings.thai_ai_gateway_url,
            "langfuse_enabled": runtime.obs.langfuse_enabled,
        },
    }
