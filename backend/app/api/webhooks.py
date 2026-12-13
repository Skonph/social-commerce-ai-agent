"""Omnichannel webhook routes: TikTok Comment/DM, LINE OA messages, Slip Upload, Damage Photo & Courier Delay."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..adapters.logistics_adapter import trigger_proactive_courier_delay
from ..adapters.slip_verifier import build_preset_slip_payload, parse_uploaded_slip_bytes
from ..graph.workflow import invoke_turn
from ..schemas.channels import LineMessageIn, TikTokCommentIn, TikTokDmIn
from .container import AppRuntime


class LogisticsDelayIn(BaseModel):
    session_id: str
    order_id: str = "ORD-SG-1002"
    delay_hours: int = 28


def _base_turn_input(
    session_id: str,
    channel: str,
    raw_user_text: str,
    tiktok_handle: Optional[str] = None,
    line_user_id: Optional[str] = None,
    order_id: Optional[str] = None,
    slip_payload: Optional[Dict[str, Any]] = None,
    damage_photo_ref: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "session_id": session_id,
        "turn_id": uuid.uuid4().hex[:8],
        "channel": channel,
        "tiktok_handle": tiktok_handle or "@nook_bkk",
        "line_user_id": line_user_id,
        "raw_user_text": raw_user_text,
        "order_id": order_id,
        "slip_payload": slip_payload,
        "damage_photo_ref": damage_photo_ref,
        "hitl_required": False,
        "hitl_decision": None,
        "tool_outputs": {},
        "citations": [],
        "flex_messages": [],
        "visited_nodes": [],
        "handoff_token": None,
    }


def _persist_turn_messages(runtime: AppRuntime, session_id: str, channel: str, user_text: str, result: Dict[str, Any]) -> None:
    runtime.store.append_message(session_id=session_id, channel=channel, role="user", content=user_text)
    if result.get("__interrupt__"):
        interrupt_msg = (
            "ได้รับรูปภาพและหลักฐานความเสียหายเรียบร้อยค่ะ กำลังส่งเรื่องให้เจ้าของร้านตรวจสอบและอนุมัติส่งชิ้นใหม่/คืนเงิน "
            "(ระบบ LangGraph พักรอ Owner HITL Approval อยู่ค่ะ)"
        )
        runtime.store.append_message(
            session_id=session_id,
            channel=channel,
            role="assistant",
            content=interrupt_msg,
            citations=list(result.get("citations") or []),
            metadata={"hitl_paused": True, "visited_nodes": result.get("visited_nodes") or []},
        )
    else:
        runtime.store.append_message(
            session_id=session_id,
            channel=channel,
            role="assistant",
            content=str(result.get("assistant_reply") or ""),
            flex_cards=list(result.get("flex_messages") or []),
            citations=list(result.get("citations") or []),
            metadata={
                "intent": result.get("intent"),
                "cost_thb": result.get("cost_thb", 0.0),
                "budget_degraded": result.get("budget_degraded", False),
                "visited_nodes": result.get("visited_nodes") or [],
                "audit_hash": result.get("gateway_audit_hash"),
                "handoff_token": result.get("handoff_token"),
            },
        )


def create_webhooks_router(runtime: AppRuntime) -> APIRouter:
    router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])

    @router.post("/tiktok/comment")
    async def tiktok_comment(body: TikTokCommentIn, request: Request) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(body.session_id, channel="tiktok_comment", tiktok_handle=body.handle)
        sid = sess["session_id"]

        turn_in = _base_turn_input(sid, "tiktok_comment", body.comment_text, tiktok_handle=body.handle)
        result = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
        _persist_turn_messages(runtime, sid, "tiktok_dm", body.comment_text, result)
        runtime.store.update_session_fields(sid, active_channel="tiktok_dm")
        return {
            "session_id": sid,
            "customer_id": result.get("customer_id"),
            "public_comment_reply": (result.get("tool_outputs") or {}).get(
                "tiktok_public_reply", "เช็คข้อความ DM จากทางร้านได้เลยค่า"
            ),
            "dm_reply": result.get("assistant_reply"),
            "handoff_token": result.get("handoff_token"),
            "result": result,
        }

    @router.post("/tiktok/dm")
    async def tiktok_dm(body: TikTokDmIn) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(body.session_id, channel="tiktok_dm", tiktok_handle=body.handle)
        sid = sess["session_id"]

        turn_in = _base_turn_input(sid, "tiktok_dm", body.message_text, tiktok_handle=body.handle)
        result = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
        _persist_turn_messages(runtime, sid, "tiktok_dm", body.message_text, result)
        return {
            "session_id": sid,
            "customer_id": result.get("customer_id"),
            "reply": result.get("assistant_reply"),
            "handoff_token": result.get("handoff_token"),
            "flex_messages": result.get("flex_messages") or [],
            "result": result,
        }

    @router.post("/line")
    async def line_message(body: LineMessageIn) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(body.session_id, channel="line_oa", line_user_id=body.line_user_id)
        sid = sess["session_id"]

        slip_payload = None
        damage_photo = None
        if body.attachment_type == "slip":
            slip_payload = build_preset_slip_payload(body.attachment_ref or "valid_990", order_id=body.order_id or "ORD-SG-1001")
        elif body.attachment_type == "damage_photo":
            damage_photo = body.attachment_ref or "damage_serum_pump_01.jpg"

        turn_in = _base_turn_input(
            sid,
            "line_oa",
            body.message_text,
            line_user_id=body.line_user_id,
            order_id=body.order_id,
            slip_payload=slip_payload,
            damage_photo_ref=damage_photo,
        )
        result = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
        _persist_turn_messages(runtime, sid, "line_oa", body.message_text, result)
        return {
            "session_id": sid,
            "customer_id": result.get("customer_id"),
            "hitl_paused": bool(result.get("__interrupt__")),
            "result": result,
        }

    @router.post("/line/slip")
    async def line_upload_slip(
        session_id: Optional[str] = Form(default=None),
        order_id: str = Form(default="ORD-SG-1001"),
        preset_slip: Optional[str] = Form(default=None),
        customer_note: str = Form(default="ส่งสลิปโอนเงินแล้วค่ะ"),
        file: Optional[UploadFile] = File(default=None),
    ) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(session_id, channel="line_oa", line_user_id="U_line_nook_001")
        sid = sess["session_id"]

        if preset_slip:
            slip_payload = build_preset_slip_payload(preset_slip, order_id=order_id)
            label = f"[Uploaded Bank Slip Preset: {preset_slip}] {customer_note}"
        elif file is not None:
            raw_bytes = await file.read()
            slip_payload = parse_uploaded_slip_bytes(raw_bytes, file.filename or "slip.jpg", order_id=order_id)
            label = f"[Uploaded Bank Slip File: {file.filename}] {customer_note}"
        else:
            raise HTTPException(status_code=400, detail="Provide either preset_slip or multipart file upload")

        turn_in = _base_turn_input(
            sid,
            "line_oa",
            label,
            line_user_id=sess.get("line_user_id") or "U_line_nook_001",
            order_id=order_id,
            slip_payload=slip_payload,
        )
        result = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
        _persist_turn_messages(runtime, sid, "line_oa", label, result)
        return {
            "session_id": sid,
            "slip_verification": result.get("tool_outputs"),
            "result": result,
        }

    @router.post("/line/damage-photo")
    async def line_upload_damage_photo(
        session_id: Optional[str] = Form(default=None),
        order_id: str = Form(default="ORD-SG-1003"),
        note: str = Form(default="ขวดเซรั่มหัวปั๊มแตกตอนเปิดกล่อง ขอเคลมเปลี่ยนขวดใหม่ค่ะ"),
        photo_ref: str = Form(default="broken_pump_evidence.jpg"),
    ) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(session_id, channel="line_oa", line_user_id="U_line_nook_001")
        sid = sess["session_id"]
        user_msg = f"[Damage Photo Attached: {photo_ref}] {note}"
        turn_in = _base_turn_input(
            sid,
            "line_oa",
            user_msg,
            line_user_id=sess.get("line_user_id") or "U_line_nook_001",
            order_id=order_id,
            damage_photo_ref=photo_ref,
        )
        result = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
        _persist_turn_messages(runtime, sid, "line_oa", user_msg, result)
        return {
            "session_id": sid,
            "hitl_paused": bool(result.get("__interrupt__")),
            "interrupt": result.get("__interrupt__"),
            "result": result,
        }

    @router.post("/logistics/delay")
    async def logistics_delay_webhook(body: LogisticsDelayIn) -> Dict[str, Any]:
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(body.session_id, channel="line_oa", line_user_id="U_line_nook_001")
        sid = sess["session_id"]

        with runtime.obs.start_span(
            "proactive.delay_alert",
            sid,
            attributes={"order_id": body.order_id, "delay_hours": body.delay_hours, "voucher_code": "SORRY100"},
            citations=["LOGISTICS-TH0123456789A"],
        ):
            out = trigger_proactive_courier_delay(runtime.store, sid, order_id=body.order_id, delay_hours=body.delay_hours)

        await runtime.sse_bus.publish(
            sid,
            "proactive_alert",
            {
                "order": out["order"],
                "voucher_code": out["voucher_code"],
                "message": out["message"],
                "flex_card": out["flex_card"],
            },
        )
        return out

    return router
