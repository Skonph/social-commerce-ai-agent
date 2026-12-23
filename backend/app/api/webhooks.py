"""Omnichannel webhook routes: hardened Simulator endpoints (SC-F-01) + live LINE OA Messaging API (SC-F-02, SC-F-07)."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..adapters.line_adapter import build_payment_receipt_flex, verify_line_signature
from ..adapters.logistics_adapter import trigger_proactive_courier_delay
from ..adapters.slip_verifier import (
    EasySlipProvider,
    SlipOKProvider,
    build_preset_slip_payload,
    parse_uploaded_slip_bytes,
    verify_slip_with_providers,
)
from ..graph.workflow import invoke_turn
from ..schemas.channels import LineMessageIn, TikTokCommentIn, TikTokDmIn
from .console import _require_console_admin
from .container import AppRuntime

MAX_SLIP_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_SLIP_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".json", ".txt"}
MAX_WEBHOOK_BODY_BYTES = 1 * 1024 * 1024


class LogisticsDelayIn(BaseModel):
    session_id: str
    order_id: str = "ORD-SG-1002"
    delay_hours: int = 28


def _is_production(runtime: AppRuntime) -> bool:
    return runtime.settings.app_env.strip().lower() in ("prod", "production")


def _guard_simulator_route(request: Request, runtime: AppRuntime) -> None:
    """Block unauthenticated demo/simulator webhooks in production & enforce console key when configured (SC-F-01)."""
    if _is_production(runtime):
        raise HTTPException(status_code=403, detail="Simulator webhook disabled in production")
    _require_console_admin(request, runtime)


def _resolve_pending_order_id(runtime: AppRuntime, customer_id: str) -> str:
    orders = runtime.store.list_orders(customer_id)
    for ord_row in orders:
        if ord_row.get("status") == "AWAITING_PAYMENT":
            return str(ord_row["order_id"])
    return str(orders[0]["order_id"]) if orders else "ORD-SG-1001"


def _build_slip_providers(runtime: AppRuntime):
    cfg = runtime.settings
    slipok = SlipOKProvider(
        branch_id=cfg.slipok_branch_id,
        api_key=cfg.slipok_api_key,
        adapter_mode=cfg.adapter_mode,
        app_env=cfg.app_env,
    )
    easyslip = EasySlipProvider(
        api_key=cfg.easyslip_api_key,
        adapter_mode=cfg.adapter_mode,
        app_env=cfg.app_env,
    )
    if cfg.slip_provider.strip().lower() == "easyslip":
        return easyslip, slipok
    return slipok, easyslip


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
        _guard_simulator_route(request, runtime)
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
    async def tiktok_dm(body: TikTokDmIn, request: Request) -> Dict[str, Any]:
        _guard_simulator_route(request, runtime)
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
    async def line_message(body: LineMessageIn, request: Request) -> Dict[str, Any]:
        _guard_simulator_route(request, runtime)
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
        request: Request,
        session_id: Optional[str] = Form(default=None),
        order_id: str = Form(default="ORD-SG-1001"),
        preset_slip: Optional[str] = Form(default=None),
        customer_note: str = Form(default="ส่งสลิปโอนเงินแล้วค่ะ"),
        file: Optional[UploadFile] = File(default=None),
    ) -> Dict[str, Any]:
        _guard_simulator_route(request, runtime)
        runtime.nodes.bind_loop(asyncio.get_running_loop())
        sess = runtime.store.ensure_session(session_id, channel="line_oa", line_user_id="U_line_nook_001")
        sid = sess["session_id"]

        if preset_slip:
            slip_payload = build_preset_slip_payload(preset_slip, order_id=order_id)
            label = f"[Uploaded Bank Slip Preset: {preset_slip}] {customer_note}"
        elif file is not None:
            _, ext = os.path.splitext((file.filename or "").lower())
            if ext and ext not in ALLOWED_SLIP_EXTENSIONS:
                raise HTTPException(status_code=400, detail=f"Unsupported slip file extension: {ext}")
            raw_bytes = await file.read()
            if len(raw_bytes) > MAX_SLIP_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail=f"Slip file exceeds maximum size ({MAX_SLIP_UPLOAD_BYTES} bytes)")
            allow_demo = runtime.settings.adapter_mode.strip().lower() != "live"
            slip_payload = parse_uploaded_slip_bytes(
                raw_bytes, file.filename or "slip.jpg", order_id=order_id, allow_demo_fallback=allow_demo
            )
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
        request: Request,
        session_id: Optional[str] = Form(default=None),
        order_id: str = Form(default="ORD-SG-1003"),
        note: str = Form(default="ขวดเซรั่มหัวปั๊มแตกตอนเปิดกล่อง ขอเคลมเปลี่ยนขวดใหม่ค่ะ"),
        photo_ref: str = Form(default="broken_pump_evidence.jpg"),
    ) -> Dict[str, Any]:
        _guard_simulator_route(request, runtime)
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
    async def logistics_delay_webhook(body: LogisticsDelayIn, request: Request) -> Dict[str, Any]:
        _guard_simulator_route(request, runtime)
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

    @router.post("/line/events")
    async def line_official_events_webhook(request: Request) -> Dict[str, Any]:
        """Official LINE Messaging API webhook: HMAC-SHA256, body cap, eventId dedup & fail-closed slip providers."""
        raw_body = await request.body()
        if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail=f"Webhook payload exceeds maximum size ({MAX_WEBHOOK_BODY_BYTES} bytes)")
        sig_header = request.headers.get("X-Line-Signature")
        secret = runtime.settings.line_channel_secret
        enforce_sig = runtime.settings.adapter_mode.strip().lower() == "live" or _is_production(runtime) or bool((secret or "").strip())
        if enforce_sig and not verify_line_signature(raw_body, sig_header, secret):
            raise HTTPException(status_code=401, detail="Invalid or missing X-Line-Signature")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON webhook body: {exc}")

        runtime.nodes.bind_loop(asyncio.get_running_loop())
        events = payload.get("events") or []
        results: List[Dict[str, Any]] = []

        for event in events:
            event_id = str(event.get("webhookEventId") or "").strip()
            if event_id and not runtime.store.mark_webhook_event_if_new(event_id):
                results.append({"webhook_event_id": event_id, "duplicate": True})
                continue

            if event.get("type") != "message":
                continue
            source = event.get("source") or {}
            line_user_id = str(source.get("userId") or "U_line_unknown")
            message = event.get("message") or {}
            msg_type = str(message.get("type") or "text")
            reply_token = str(event.get("replyToken") or "")

            sess = runtime.store.ensure_session(
                session_id=f"line_{line_user_id}",
                channel="line_oa",
                line_user_id=line_user_id,
            )
            sid = sess["session_id"]
            cid = sess["customer_id"]

            if msg_type == "text":
                user_text = str(message.get("text") or "")
                turn_in = _base_turn_input(sid, "line_oa", user_text, line_user_id=line_user_id)
                out = await asyncio.to_thread(invoke_turn, runtime.graph, sid, turn_in)
                _persist_turn_messages(runtime, sid, "line_oa", user_text, out)
                reply_text = str(out.get("assistant_reply") or "ได้รับข้อความเรียบร้อยค่ะ")
                flex_cards = list(out.get("flex_messages") or [])
                slip_status = None
                provider_meta = None
            elif msg_type == "image":
                msg_id = str(message.get("id") or "")
                raw_img = await asyncio.to_thread(runtime.line_client.fetch_message_content, msg_id)
                target_order_id = _resolve_pending_order_id(runtime, cid)
                qr_text = raw_img.decode("utf-8", errors="ignore").strip()
                primary_p, secondary_p = _build_slip_providers(runtime)
                pending_fields = list(runtime.pii_vault.get_captured_fields(sid).keys())
                slip_res, provider_meta = await asyncio.to_thread(
                    verify_slip_with_providers,
                    runtime.store,
                    sid,
                    cid,
                    qr_text,
                    target_order_id,
                    primary_p,
                    secondary_p,
                    pending_fields,
                )
                if slip_res.status == "PAID":
                    runtime.pii_vault.rehydrate_for_crm(sid, cid, target_order_id, runtime.store)
                    flex_cards = [build_payment_receipt_flex(slip_res)]
                else:
                    flex_cards = []
                slip_status = slip_res.status
                reply_text = slip_res.reason
                user_text = f"[LINE Image Slip: {msg_id}]"
                runtime.store.append_message(session_id=sid, channel="line_oa", role="user", content=user_text)
                runtime.store.append_message(
                    session_id=sid,
                    channel="line_oa",
                    role="assistant",
                    content=reply_text,
                    flex_cards=flex_cards,
                    metadata={"slip_status": slip_status, "order_id": target_order_id, **(provider_meta or {})},
                )
            else:
                continue

            dispatch = None
            if reply_token:
                dispatch = await asyncio.to_thread(
                    runtime.line_client.reply_flex, reply_token, reply_text, flex_cards
                )
            results.append(
                {
                    "session_id": sid,
                    "message_type": msg_type,
                    "reply_dispatched": dispatch,
                    "slip_status": slip_status,
                    "provider_meta": provider_meta,
                }
            )

        return {"status": "ok", "processed": len(results), "results": results}

    return router
