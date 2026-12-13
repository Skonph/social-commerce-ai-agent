"""LangGraph node implementations with deterministic tool calls, PDPA gate, HITL interrupt(), and OTel tracing."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Dict, List

from langgraph.types import interrupt

from ..adapters.catalog_db import (
    SKU_CATALOG,
    detect_skus_in_query,
    search_catalog_rag,
    summarize_verified_reviews,
)
from ..adapters.line_adapter import (
    build_bundle_quote_flex,
    build_payment_receipt_flex,
    build_product_value_flex,
    build_promptpay_qr_flex,
    build_tracking_flex,
)
from ..adapters.logistics_adapter import get_tracking_status
from ..adapters.pricing_tool import calculate_bundle_quote, calculate_unit_economics
from ..adapters.slip_verifier import verify_thai_bank_slip
from ..adapters.tiktok_adapter import build_comment_auto_dm_reply, is_comment_to_dm_trigger
from ..config import Settings
from ..governance.gateway_client import ThaiAiGatewayClient
from ..governance.pii_vault import SessionPiiVault
from ..observability.sse_bus import SessionSSEBus
from ..observability.telemetry import ObservabilityManager
from ..storage.sqlite_db import CommerceSQLiteStore
from .state import CustomerSessionState


class AgentNodes:
    def __init__(
        self,
        settings: Settings,
        store: CommerceSQLiteStore,
        pii_vault: SessionPiiVault,
        gateway: ThaiAiGatewayClient,
        obs: ObservabilityManager,
        sse_bus: SessionSSEBus,
    ):
        self.settings = settings
        self.store = store
        self.pii_vault = pii_vault
        self.gateway = gateway
        self.obs = obs
        self.sse_bus = sse_bus
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.obs.bind_loop(loop)

    def _emit(self, session_id: str, event_type: str, data: Dict[str, Any]) -> None:
        self.sse_bus.publish_threadsafe(self._loop, session_id, event_type, data)

    def _append_node(self, state: CustomerSessionState, node_name: str, extra: Dict[str, Any] | None = None) -> List[str]:
        visited = list(state.get("visited_nodes") or [])
        visited.append(node_name)
        self._emit(state["session_id"], "graph_node", {"node": node_name, "visited": visited, **(extra or {})})
        return visited

    def normalize_identity(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        with self.obs.start_span("langgraph.node.normalize_identity", sid, {"channel": state.get("channel", "line_oa")}):
            sess = self.store.ensure_session(
                sid,
                channel=state.get("channel", "line_oa"),
                tiktok_handle=state.get("tiktok_handle"),
                line_user_id=state.get("line_user_id"),
            )
            visited = self._append_node(state, "normalize_identity", {"customer_id": sess["customer_id"], "channel": sess["active_channel"]})
            return {
                "customer_id": sess["customer_id"],
                "active_sku_id": state.get("active_sku_id") or sess.get("active_sku_id") or "SG-SERUM-50",
                "cart": state.get("cart") or sess.get("cart") or [{"sku_id": "SG-SERUM-50", "quantity": 1}],
                "tiktok_handle": sess.get("tiktok_handle") or "@nook_bkk",
                "line_user_id": sess.get("line_user_id"),
                "visited_nodes": visited,
            }

    def pdpa_ingest_screen(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        raw_text = state.get("raw_user_text") or ""
        with self.obs.start_span("langgraph.node.pdpa_ingest_screen", sid, {"channel": state.get("channel", "line_oa")}):
            masked_text, findings = self.pii_vault.mask_and_capture(sid, raw_text)
            visited = self._append_node(
                state,
                "pdpa_ingest_screen",
                {"pii_count": len(findings), "entities": [f.entity_type for f in findings]},
            )
            return {
                "masked_user_text": masked_text,
                "pdpa_diff": {
                    "raw_text": raw_text,
                    "masked_text": masked_text,
                    "findings": [f.model_dump() for f in findings],
                },
                "visited_nodes": visited,
            }

    def budget_check(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        with self.obs.start_span("langgraph.node.budget_check", sid):
            budget = self.store.get_budget_status()
            degraded = bool(budget.degraded)
            visited = self._append_node(state, "budget_check", {"degraded": degraded, "remaining_thb": budget.remaining_thb})
            return {"budget_degraded": degraded, "visited_nodes": visited}

    def route_after_budget(self, state: CustomerSessionState) -> str:
        return "budget_degraded_template" if state.get("budget_degraded") else "intent_router"

    def intent_router(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        text = (state.get("masked_user_text") or state.get("raw_user_text") or "").lower()
        channel = state.get("channel") or "line_oa"

        with self.obs.start_span("langgraph.node.intent_router", sid, {"channel": channel}):
            if state.get("slip_payload") is not None or "สลิป" in text or "slip" in text or "โอนแล้ว" in text:
                intent = "payment_slip_verify"
            elif (
                state.get("damage_photo_ref")
                or "คืนเงิน" in text
                or "refund" in text
                or "พัง" in text
                or "แตก" in text
                or "เสียหาย" in text
                or "damage" in text
                or "broken" in text
                or "เคลม" in text
            ):
                intent = "postsale_return_triage"
            elif (
                "ถึงไหน" in text
                or "ส่งยัง" in text
                or "เลขพัสดุ" in text
                or "wismo" in text
                or "track" in text
                or "tracking" in text
                or "kerry" in text
                or "flash" in text
                or "ord-sg-1002" in text
            ):
                intent = "postsale_wismo"
            elif (
                "รีวิวผลใช้" in text
                or "ให้คะแนน" in text
                or "leave review" in text
                or ("ได้รับของแล้ว" in text and "ดาว" in text)
            ):
                intent = "review_collector"
            elif (
                "brand x" in text
                or "แพง" in text
                or "ลดได้มั้ย" in text
                or "ลดได้" in text
                or "คุ้ม" in text
                or "ราคา" in text
                or "กี่วัน" in text
                or "กี่ครั้ง" in text
                or "price" in text
                or "bundle" in text
                or "เซต" in text
                or "duo" in text
                or "compare" in text
                or "value" in text
                or "cheaper" in text
                or "why shouldn't" in text
                or "ส่งฟรี" in text
                or channel == "tiktok_comment"
                or is_comment_to_dm_trigger(text)
            ):
                intent = "presale_value_math"
            elif "รีวิว" in text or "review" in text or "ทน" in text or "durable" in text or "ใช้ดีจริง" in text:
                intent = "presale_social_proof"
            elif (
                "แพ้" in text
                or "niacinamide" in text
                or "ผิว" in text
                or "skin" in text
                or "ไซส์" in text
                or "size" in text
                or "สูง" in text
                or "น้ำหนัก" in text
                or "ส่วนผสม" in text
                or "ingredient" in text
                or "spf" in text
                or "กันแดด" in text
            ):
                intent = "presale_rag_fit"
            else:
                intent = "presale_value_math"

            visited = self._append_node(state, "intent_router", {"intent": intent})
            return {"intent": intent, "visited_nodes": visited}

    def route_by_intent(self, state: CustomerSessionState) -> str:
        return state.get("intent") or "presale_value_math"

    def _run_deterministic_value_math(self, state: CustomerSessionState) -> Dict[str, Any]:
        raw = state.get("raw_user_text") or ""
        sku_ids = detect_skus_in_query(raw, default_sku=state.get("active_sku_id") or "SG-SERUM-50")
        primary_sku = sku_ids[0]
        lower = raw.lower()
        compare_comp = any(k in lower for k in ("brand x", "200", "compare", "เทียบ", "why shouldn't", "คุ้มกว่า", "less"))
        econ = calculate_unit_economics(primary_sku, compare_competitor=compare_comp)

        bundle_items = [{"sku_id": sid, "quantity": 1} for sid in sku_ids]
        if ("duo" in lower or "เซต" in lower or "bundle" in lower or "โปรคู่" in lower) and len(bundle_items) == 1:
            bundle_items = [{"sku_id": "SG-SERUM-50", "quantity": 1}, {"sku_id": "SG-UV-40", "quantity": 1}]
        quote = calculate_bundle_quote(bundle_items)
        rev_summary = summarize_verified_reviews(self.store, sku_id=primary_sku) if compare_comp else None

        flex_cards = [build_product_value_flex(econ)]
        if len(bundle_items) > 1 or "bundle" in lower or "เซต" in lower or "duo" in lower:
            flex_cards.append(build_bundle_quote_flex(quote))
        if "พร้อมเพย์" in lower or "promptpay" in lower or "โอน" in lower or "สั่งซื้อ" in lower or "checkout" in lower:
            flex_cards.append(build_promptpay_qr_flex("ORD-SG-1001", quote.total_thb))

        citations = [SKU_CATALOG[primary_sku]["spec_id"]]
        if rev_summary:
            citations.extend(rev_summary["citations"])

        handoff_token = None
        if state.get("channel") in ("tiktok_comment", "tiktok_dm"):
            handoff_token = self.store.create_handoff_token(state["session_id"])

        return {
            "primary_sku": primary_sku,
            "econ": econ.model_dump(),
            "quote": quote.model_dump(),
            "reviews": rev_summary,
            "flex_cards": flex_cards,
            "citations": citations,
            "handoff_token": handoff_token,
        }

    def presale_value_math(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        with self.obs.start_span("langgraph.node.presale_value_math", sid):
            res = self._run_deterministic_value_math(state)
            econ = res["econ"]
            quote = res["quote"]
            self.store.update_session_fields(sid, active_sku_id=res["primary_sku"])

            if state.get("channel") == "tiktok_comment":
                auto_dm = build_comment_auto_dm_reply(
                    state.get("tiktok_handle") or "@nook_bkk",
                    econ["name_th"],
                    econ["thb_per_use"],
                    econ["price_thb"],
                    res["handoff_token"] or "",
                )
                draft = auto_dm["dm_text"]
                res["tiktok_public_reply"] = auto_dm["public_comment_reply"]
            else:
                lines = [
                    f"สรุปความคุ้มค่า **{econ['name_th']}** (คำนวณจริงจากระบบ Deterministic Tool):",
                    f"• ราคา {econ['price_thb']} บาท ({econ['volume_or_unit_label']}, ใช้ได้ {econ['estimated_uses']} ครั้ง) = เฉลี่ย **{econ['thb_per_use']} บาท/ครั้ง**"
                    + (f" หรือ **{econ['thb_per_ml']} บาท/มล.**" if econ.get("thb_per_ml") else ""),
                ]
                if econ.get("competitor_name"):
                    lines.append(
                        f"• เทียบกับ {econ['competitor_name']} ({econ['competitor_price_thb']} บาท / 15 มล. / 25 ครั้ง = {econ['competitor_thb_per_use']} บาท/ครั้ง): "
                        f"SiamGlow ประหยัดต่อครั้งกว่าถึง **{econ['savings_per_use_pct']}%**"
                    )
                if len(quote["items"]) > 1:
                    ship_label = "ส่งฟรี!" if quote["free_shipping_applied"] else f"ค่าส่ง {quote['shipping_fee_thb']} บาท"
                    lines.append(
                        f"• โปรเซต {quote['discount_reason']}: ลด -{quote['discount_thb']} บาท เหลือสุทธิ **{quote['total_thb']} บาท** ({ship_label})"
                    )
                else:
                    ship_note = "ส่งฟรี Flash/Kerry ทันที (ครบ 990 บาท)" if quote["free_shipping_applied"] else f"เพิ่มอีก {quote['amount_to_free_shipping_thb']} บาทเพื่อรับสิทธิ์ส่งฟรี (ค่าส่งปกติ {quote['shipping_fee_thb']} บาท)"
                    lines.append(f"• การจัดส่ง: {ship_note}")
                if econ.get("honest_tradeoffs"):
                    lines.append(f"• ข้อควรพิจารณาก่อนตัดสินใจ: {econ['honest_tradeoffs'][0]}")
                if res.get("reviews"):
                    rv = res["reviews"]
                    lines.append(
                        f"• รีวิวผู้ซื้อจริง ({rv['verified_reviews_count']} ราย, {rv['average_rating']}/5 ดาว): {', '.join(rv['citations'][:2])}"
                    )
                if res.get("handoff_token"):
                    lines.append(f"• กดลิงก์ต่อที่ LINE OA ได้เลย (ข้อมูลตามไปอัตโนมัติ): Handoff Token `{res['handoff_token']}`")
                draft = "\n".join(lines)

            self._emit(sid, "tool_call", {"tool": "calculate_unit_economics + calculate_bundle_quote", "output": res})
            visited = self._append_node(state, "presale_value_math", {"citations": res["citations"]})
            return {
                "active_sku_id": res["primary_sku"],
                "tool_outputs": res,
                "citations": res["citations"],
                "flex_messages": res["flex_cards"],
                "assistant_reply": draft,
                "handoff_token": res["handoff_token"],
                "visited_nodes": visited,
            }

    def presale_rag_fit(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        raw = state.get("raw_user_text") or ""
        with self.obs.start_span("langgraph.node.presale_rag_fit", sid) as span:
            chunks = search_catalog_rag(raw, active_sku_id=state.get("active_sku_id") or "SG-SERUM-50")
            citations = [c["doc_id"] for c in chunks]
            span.set_attribute("rag.citations", ",".join(citations))

            primary = chunks[0]["sku_id"] if chunks else "SG-SERUM-50"
            econ = calculate_unit_economics(primary)
            flex = build_product_value_flex(econ)
            lower = raw.lower()

            if primary == "SG-UV-40" or "niacinamide" in lower or "แพ้" in lower:
                draft = (
                    "แจ้งข้อมูลตรงไปตรงมาเพื่อความปลอดภัยของผิวนะคะ:\n"
                    f"• รุ่น **Silky UV Fluid SPF50+ (`SG-UV-40`)** มีส่วนผสม **0.5% Niacinamide** "
                    "(แม้ไม่มีน้ำหอมและแอลกอฮอล์) หากคุณลูกค้าทราบว่า **แพ้ Niacinamide** แนะนำให้ทดสอบใต้ท้องแขน/กราม 24 ชม. หรือหลีกเลี่ยงตัวนี้ก่อนค่ะ [{c0}]\n"
                    "• ทางเลือกที่ปลอดภัยกว่าสำหรับผิวแพ้ Niacinamide: แนะนำ **Hydra-Barrier Serum 50ml (`SG-SERUM-50`)** ซึ่ง **Niacinamide 0% / Fragrance-Free** (ราคา 990 บ. / 9.43 บ./ครั้ง) คู่กับร่มหรือเสื้อคลุมกันยูวี [`SPEC-SG-SERUM-50`]"
                ).replace("{c0}", citations[0])
            elif primary == "SG-LINEN-UV":
                sku = SKU_CATALOG["SG-LINEN-UV"]
                draft = (
                    f"ข้อมูลไซส์จริงจากตารางฟิตเสื้อ **{sku['name_th']}** [`SPEC-SG-LINEN-UV`]:\n"
                    "• S (สูง 155-164 ซม., 45-54 กก.) | M (165-172 ซม., 55-66 กก.) | L (173-179 ซม., 67-75 กก.) | XL (176-186 ซม., 75-88 กก.)\n"
                    f"• ข้อสังเกตตรงไปตรงมา: {sku['honest_tradeoffs'][0]} | {sku['honest_tradeoffs'][1]}"
                )
            else:
                sku = SKU_CATALOG[primary]
                draft = (
                    f"ข้อมูลจากสเปกสินค้าจริง **{sku['name_th']}** [`{sku['spec_id']}`]:\n"
                    f"• สารสำคัญ: {', '.join(sku['key_actives'])} (Fragrance-Free={sku['fragrance_free']}, Niacinamide={sku['niacinamide_pct']}%)\n"
                    f"• เหมาะกับ: {sku['fit_notes']}\n"
                    f"• Trade-off ที่แจ้งตามจริง: {' / '.join(sku['honest_tradeoffs'])}"
                )

            output_obj = {"rag_chunks": chunks, "citations": citations}
            self._emit(sid, "tool_call", {"tool": "search_catalog_rag", "output": output_obj})
            visited = self._append_node(state, "presale_rag_fit", {"citations": citations})
            return {
                "active_sku_id": primary,
                "tool_outputs": output_obj,
                "citations": citations,
                "flex_messages": [flex],
                "assistant_reply": draft,
                "visited_nodes": visited,
            }

    def presale_social_proof(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        skus = detect_skus_in_query(state.get("raw_user_text") or "", default_sku=state.get("active_sku_id") or "SG-SERUM-50")
        target_sku = skus[0]
        with self.obs.start_span("langgraph.node.presale_social_proof", sid, {"sku_id": target_sku}) as span:
            summary = summarize_verified_reviews(self.store, sku_id=target_sku)
            citations = summary["citations"]
            span.set_attribute("rag.citations", ",".join(citations))
            highlights = "\n".join(
                f"  - [{h['review_id']}] {h['buyer_label']} ({h['rating']}/5, ผิว {h['skin_type']}): \"{h['quote_th']}\""
                for h in summary["highlights"][:3]
            )
            draft = (
                f"สรุปความพึงพอใจจากผู้ซื้อจริง (Verified Purchase) สำหรับ `{target_sku}`:\n"
                f"• คะแนนเฉลี่ย **{summary['average_rating']}/5.0** ({summary['verified_reviews_count']} รีวิว) | ความพึงพอใจเชิงบวก **{summary['positive_sentiment_pct']}%** | ระยะเวลาใช้งานเฉลี่ย **{summary['avg_durability_weeks']} สัปดาห์**\n"
                f"{highlights}"
            )
            self._emit(sid, "tool_call", {"tool": "summarize_verified_reviews", "output": summary})
            visited = self._append_node(state, "presale_social_proof", {"citations": citations})
            return {
                "tool_outputs": summary,
                "citations": citations,
                "assistant_reply": draft,
                "visited_nodes": visited,
            }

    def payment_slip_verify(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        cid = state.get("customer_id") or "cust_demo_nook"
        order_id = state.get("order_id") or "ORD-SG-1001"
        slip_payload = state.get("slip_payload")
        with self.obs.start_span("langgraph.node.payment_slip_verify", sid, {"order_id": order_id}):
            if not slip_payload:
                qr_flex = build_promptpay_qr_flex(order_id, "990.00")
                draft = f"กรุณากดปุ่ม **Upload Bank Slip** เพื่อส่งสลิปโอนเงินสำหรับออเดอร์ #{order_id} (ยอดชำระ 990.00 บาท) ระบบจะตรวจสอบยอดและอัปเดตสถานะให้อัตโนมัติค่ะ"
                visited = self._append_node(state, "payment_slip_verify", {"status": "AWAITING_SLIP"})
                return {
                    "tool_outputs": {"status": "AWAITING_SLIP", "order_id": order_id},
                    "flex_messages": [qr_flex],
                    "assistant_reply": draft,
                    "visited_nodes": visited,
                }

            # Re-hydrate PII ONLY inside backend CRM write when slip verifies PAID
            pending_fields = list(self.pii_vault.get_captured_fields(sid).keys())
            res = verify_thai_bank_slip(
                self.store,
                session_id=sid,
                customer_id=cid,
                slip_payload=slip_payload,
                order_id=order_id,
                rehydrated_fields=pending_fields,
            )
            flex_cards = []
            if res.status == "PAID":
                rehydrated = self.pii_vault.rehydrate_for_crm(sid, cid, order_id, self.store)
                res.crm_rehydrated = bool(rehydrated)
                res.rehydrated_fields = rehydrated
                flex_cards.append(build_payment_receipt_flex(res))
                draft = (
                    f"ยืนยันสลิปสำเร็จ! {res.reason}\n"
                    f"• สถานะออเดอร์ #{res.order_id}: **PAID** พร้อมจัดส่ง Flash Express"
                    + (f"\n• ระบบ PDPA Re-hydration บันทึกข้อมูลจัดส่ง ({', '.join(rehydrated)}) ลงฐานข้อมูล CRM อย่างปลอดภัยเรียบร้อยค่ะ" if rehydrated else "")
                )
            elif res.status == "UNDERPAID":
                draft = (
                    f"พบยอดโอนไม่ครบตามจำนวนค่ะ ({res.extracted_amount_thb} บาท จากยอดที่ต้องชำระ {res.expected_amount_thb} บาท)\n"
                    f"• ยอดขาดคงเหลือ: **{res.shortfall_thb} บาท** กรุณาโอนส่วนต่างและส่งสลิปเพิ่มเติมได้เลยนะคะ"
                )
            elif res.status == "DUPLICATE_SLIP_REF":
                draft = (
                    f"ขออภัยค่ะ สลิปเลขอ้างอิง `{res.trans_ref}` ถูกใช้งานไปแล้วในระบบ (ป้องกันสลิปซ้ำ / Replay Protection) "
                    "กรุณาตรวจสอบสลิปใหม่อีกครั้งนะคะ"
                )
            else:
                draft = (
                    f"ไม่สามารถยืนยันสลิปนี้ได้ค่ะ ({res.reason}) "
                    "กรุณาตรวจสอบบัญชีผู้รับ (`SiamGlow Studio Co., Ltd.`) หรือส่งสลิปที่มี QR Code ชัดเจนจากแอปธนาคารอีกครั้งค่ะ"
                )

            self._emit(sid, "tool_call", {"tool": "verify_thai_bank_slip", "output": res.model_dump()})
            visited = self._append_node(state, "payment_slip_verify", {"slip_status": res.status, "crm_rehydrated": res.crm_rehydrated})
            return {
                "tool_outputs": res.model_dump(),
                "citations": [f"SLIP-{res.trans_ref}"],
                "flex_messages": flex_cards,
                "assistant_reply": draft,
                "visited_nodes": visited,
            }

    def postsale_wismo(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        order_id = state.get("order_id") or "ORD-SG-1002"
        with self.obs.start_span("langgraph.node.postsale_wismo", sid, {"order_id": order_id}):
            tracking = get_tracking_status(self.store, order_id=order_id)
            order = tracking["order"]
            voucher_note = f"\n• โค้ดส่วนลดปลอบใจที่ได้รับ: `{order['voucher_code']}`" if order.get("voucher_code") else ""
            draft = (
                f"สถานะพัสดุออเดอร์ #{order['order_id']} ({order.get('courier')} `{order.get('tracking_no')}`):\n"
                f"• สถานะล่าสุด: **{order['status']}** — {order.get('tracking_stage')}{voucher_note}"
            )
            self._emit(sid, "tool_call", {"tool": "get_tracking_status", "output": order})
            visited = self._append_node(state, "postsale_wismo", {"order_status": order["status"]})
            return {
                "tool_outputs": order,
                "citations": [f"LOGISTICS-{order.get('tracking_no')}"],
                "flex_messages": [tracking["flex_card"]],
                "assistant_reply": draft,
                "visited_nodes": visited,
            }

    def postsale_return_triage(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        raw = (state.get("raw_user_text") or "").lower()
        # Infer order_id deterministically if caller mentions old/15-day order vs recent damaged order
        order_id = state.get("order_id")
        if not order_id:
            if "ord-sg-1004" in raw or "15 วัน" in raw or "15 day" in raw or "สองอาทิตย์" in raw or "เสื้อ" in raw or "linen" in raw:
                order_id = "ORD-SG-1004"
            else:
                order_id = "ORD-SG-1003"

        with self.obs.start_span("langgraph.node.postsale_return_triage", sid, {"order_id": order_id}):
            order = self.store.get_order(order_id) or self.store.get_order("ORD-SG-1003")
            days_ago = order.get("delivered_days_ago") if order else 2
            within_window = days_ago is not None and int(days_ago) <= self.settings.return_window_days
            photo_ref = state.get("damage_photo_ref")
            case_id = f"RET-{order['order_id']}"

            if not within_window:
                case = self.store.upsert_return_case(
                    case_id=case_id,
                    session_id=sid,
                    order_id=order["order_id"],
                    reason=state.get("masked_user_text") or "Refund request",
                    photo_attached=bool(photo_ref),
                    photo_ref=photo_ref,
                    within_window=False,
                    status="DECLINED_OUT_OF_WINDOW",
                )
                draft = (
                    f"ต้องขออภัยในความไม่สะดวกด้วยนะคะ จากการตรวจสอบออเดอร์ #{order['order_id']} "
                    f"จัดส่งสำเร็จเมื่อ **{days_ago} วันที่แล้ว** ซึ่งเกินระยะเวลารับประกันเปลี่ยน/คืนสินค้า **{self.settings.return_window_days} วัน** ตามนโยบายร้าน [`POLICY-RET-7D`] "
                    "จึงไม่สามารถอนุมัติคืนเงินอัตโนมัติได้ค่ะ หากต้องการให้แอดมินช่วยดูแลเป็นกรณีพิเศษ (เช่น คูปองส่วนลดซื้อซ้ำ) แจ้งได้เลยนะคะ"
                )
                self._emit(sid, "tool_call", {"tool": "validate_return_window", "output": case})
                visited = self._append_node(state, "postsale_return_triage", {"within_window": False, "hitl_required": False})
                return {
                    "order_id": order["order_id"],
                    "hitl_required": False,
                    "tool_outputs": case,
                    "citations": ["POLICY-RET-7D"],
                    "assistant_reply": draft,
                    "visited_nodes": visited,
                }

            if not photo_ref:
                case = self.store.upsert_return_case(
                    case_id=case_id,
                    session_id=sid,
                    order_id=order["order_id"],
                    reason=state.get("masked_user_text") or "Damaged item report",
                    photo_attached=False,
                    photo_ref=None,
                    within_window=True,
                    status="AWAITING_EVIDENCE_PHOTO",
                )
                draft = (
                    f"ทางร้านต้องขออภัยอย่างสูงที่สินค้าออเดอร์ #{order['order_id']} เสียหายนะคะ (อยู่ภายในประกัน {self.settings.return_window_days} วัน: ส่งเมื่อ {days_ago} วันที่แล้ว)\n"
                    "• รบกวนคุณลูกค้ากดปุ่ม **Upload Damage Photo** ส่งรูปภาพจุดที่เสียหายเข้ามา เพื่อส่งต่อให้เจ้าของร้านอนุมัติส่งชิ้นใหม่หรือคืนเงินให้ทันทีค่ะ"
                )
                self._emit(sid, "tool_call", {"tool": "validate_return_window", "output": case})
                visited = self._append_node(state, "postsale_return_triage", {"within_window": True, "awaiting_photo": True})
                return {
                    "order_id": order["order_id"],
                    "hitl_required": False,
                    "tool_outputs": case,
                    "citations": ["POLICY-RET-7D"],
                    "assistant_reply": draft,
                    "visited_nodes": visited,
                }

            # Valid window + Photo evidence attached -> escalate to HITL Owner Approval!
            case = self.store.upsert_return_case(
                case_id=case_id,
                session_id=sid,
                order_id=order["order_id"],
                reason=state.get("masked_user_text") or "Damaged item claim with photo",
                photo_attached=True,
                photo_ref=photo_ref,
                within_window=True,
                status="PENDING_OWNER_HITL",
            )
            self.store.update_order(order["order_id"], status="RETURN_PENDING_OWNER")
            payload = {
                "case_id": case_id,
                "order_id": order["order_id"],
                "sku_summary": order["sku_summary"],
                "total_thb": order["total_thb"],
                "delivered_days_ago": days_ago,
                "photo_ref": photo_ref,
                "customer_reason": state.get("masked_user_text") or "Damaged item claim",
            }
            self.store.update_session_fields(sid, hitl_status="pending", hitl_payload=payload)
            self._emit(sid, "hitl_interrupt", payload)
            visited = self._append_node(state, "postsale_return_triage", {"within_window": True, "hitl_required": True})
            return {
                "order_id": order["order_id"],
                "hitl_required": True,
                "hitl_case_id": case_id,
                "tool_outputs": payload,
                "citations": ["POLICY-RET-7D", f"EVIDENCE-{photo_ref}"],
                "visited_nodes": visited,
            }

    def route_after_return_triage(self, state: CustomerSessionState) -> str:
        return "hitl_owner_approval" if state.get("hitl_required") else "response_composer"

    def hitl_owner_approval(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        order_id = state.get("order_id") or "ORD-SG-1003"
        case_id = state.get("hitl_case_id") or f"RET-{order_id}"
        payload = state.get("tool_outputs") or {"case_id": case_id, "order_id": order_id}

        # Suspend graph execution until owner submits Command(resume={...})
        decision_obj = interrupt(
            {
                "type": "return_owner_approval",
                "session_id": sid,
                **payload,
            }
        )

        with self.obs.start_span("langgraph.node.hitl_owner_approval", sid, {"order_id": order_id, "decision": str(decision_obj)}):
            decision = str(decision_obj.get("decision") if isinstance(decision_obj, dict) else decision_obj)
            note = str(decision_obj.get("owner_note", "")) if isinstance(decision_obj, dict) else ""

            if decision == "approve_replacement":
                new_status = "REPLACEMENT_APPROVED"
                msg = f"เจ้าของร้านอนุมัติ **ส่งสินค้าชิ้นใหม่ทดแทนฟรี (Free Replacement)** สำหรับออเดอร์ #{order_id} แล้วค่ะ! กำลังจัดส่งด่วน Flash Express ให้ภายในวันนี้"
            elif decision == "approve_refund":
                new_status = "REFUND_APPROVED"
                msg = f"เจ้าของร้านอนุมัติ **คืนเงินเต็มจำนวน 990.00 บาท** สำหรับออเดอร์ #{order_id} แล้วค่ะ (โอนคืนภายใน 24 ชม.)"
            else:
                new_status = "RETURN_REJECTED"
                msg = f"เจ้าของร้านพิจารณาคำขอเคลมออเดอร์ #{order_id} แล้ว: ไม่สามารถอนุมัติคืนเงิน/เปลี่ยนสินค้าได้"

            if note:
                msg += f"\n• หมายเหตุร้าน: {note}"

            self.store.update_order(order_id, status=new_status)
            self.store.upsert_return_case(
                case_id=case_id,
                session_id=sid,
                order_id=order_id,
                reason=str(payload.get("customer_reason") or "Damaged claim"),
                photo_attached=True,
                photo_ref=payload.get("photo_ref"),
                within_window=True,
                status=new_status,
                owner_note=note,
            )
            self.store.update_session_fields(sid, hitl_status="resolved", hitl_payload={**payload, "decision": decision, "owner_note": note})
            visited = self._append_node(state, "hitl_owner_approval", {"decision": decision})
            return {
                "hitl_decision": {"decision": decision, "owner_note": note},
                "assistant_reply": msg,
                "visited_nodes": visited,
            }

    def review_collector(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        with self.obs.start_span("langgraph.node.review_collector", sid):
            added = self.store.add_review(
                sku_id=state.get("active_sku_id") or "SG-SERUM-50",
                buyer_label=state.get("tiktok_handle") or "Verified LINE Buyer",
                rating=5,
                skin_type="sensitive",
                height_cm=165,
                weight_kg=54,
                quote_th=state.get("masked_user_text") or "ได้รับของแล้ว แพ็คดีมากค่ะ",
                quote_en="Verified post-delivery attribute feedback recorded.",
            )
            draft = f"ขอบคุณสำหรับรีวิวจริงมากๆ เลยนะคะ! ระบบบันทึกรีวิว `{added['review_id']}` เพื่อช่วยเพื่อนๆ ที่สภาพผิวใกล้เคียงกันตัดสินใจง่ายขึ้นแล้วค่ะ"
            visited = self._append_node(state, "review_collector", {"review_id": added["review_id"]})
            return {
                "tool_outputs": added,
                "citations": [added["review_id"]],
                "assistant_reply": draft,
                "visited_nodes": visited,
            }

    def budget_degraded_template(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        with self.obs.start_span("langgraph.node.budget_degraded_template", sid, {"budget_degraded": True}):
            res = self._run_deterministic_value_math(state)
            econ = res["econ"]
            # Call gateway client solely to log the 429 degraded governance diff at 0.00 THB cost
            gw_res = self.gateway.screen_and_synthesize(
                session_id=sid,
                turn_id=state.get("turn_id") or uuid.uuid4().hex[:8],
                raw_user_text=state.get("raw_user_text") or "",
                grounded_draft="",
                rag_chunks=[],
            )
            draft = (
                "[โหมดประหยัดงบอัตโนมัติ (0.00 THB LLM Cost — ใช้งบ AI ประจำวันครบแล้ว)]\n"
                f"• ข้อมูลราคาจากระบบคำนวณแม่นยำ 100%: **{econ['name_th']}** ราคา {econ['price_thb']} บาท ({econ['estimated_uses']} ครั้ง = **{econ['thb_per_use']} บาท/ครั้ง**)\n"
                "• สำหรับคำถามเฉพาะทาง แอดมินเจ้าของร้านจะรีบมาตอบกลับทันทีค่ะ"
            )
            budget = self.store.get_budget_status()
            visited = self._append_node(state, "budget_degraded_template", {"cost_thb": 0.0, "degraded": True})
            self._emit(sid, "cost_update", budget.model_dump())
            self._emit(sid, "pdpa_diff", {**(state.get("pdpa_diff") or {}), "gateway_action": gw_res.gateway_action, "cost_thb": 0.0})
            self._emit(
                sid,
                "assistant_message",
                {"content": draft, "flex_cards": res["flex_cards"], "citations": res["citations"], "degraded": True},
            )
            return {
                "budget_degraded": True,
                "tool_outputs": res,
                "citations": res["citations"],
                "flex_messages": res["flex_cards"],
                "assistant_reply": draft,
                "cost_thb": 0.0,
                "gateway_audit_hash": gw_res.audit_hash,
                "visited_nodes": visited,
            }

    def response_composer(self, state: CustomerSessionState) -> Dict[str, Any]:
        sid = state["session_id"]
        turn_id = state.get("turn_id") or uuid.uuid4().hex[:8]
        raw = state.get("raw_user_text") or ""
        draft = state.get("assistant_reply") or ""
        citations = list(state.get("citations") or [])
        with self.obs.start_span("langgraph.node.response_composer", sid, {"intent": state.get("intent", "")}, citations=citations):
            rag_chunks = []
            if isinstance(state.get("tool_outputs"), dict) and state["tool_outputs"].get("rag_chunks"):
                rag_chunks = state["tool_outputs"]["rag_chunks"]
            gw = self.gateway.screen_and_synthesize(
                session_id=sid,
                turn_id=turn_id,
                raw_user_text=raw,
                grounded_draft=draft,
                rag_chunks=rag_chunks,
            )
            if gw.budget_exhausted:
                # Gateway itself returned HTTP 429 mid-turn -> fail safely to deterministic zero-cost template
                degraded_reply = (
                    "[โหมดประหยัดงบอัตโนมัติ (Gateway 429 — 0.00 THB)]\n" + draft
                )
                budget = self.store.get_budget_status()
                visited = self._append_node(state, "response_composer", {"degraded_429": True, "cost_thb": 0.0})
                self._emit(sid, "cost_update", budget.model_dump())
                self._emit(
                    sid,
                    "assistant_message",
                    {"content": degraded_reply, "flex_cards": state.get("flex_messages") or [], "citations": citations, "degraded": True},
                )
                return {
                    "budget_degraded": True,
                    "assistant_reply": degraded_reply,
                    "cost_thb": 0.0,
                    "gateway_audit_hash": gw.audit_hash,
                    "visited_nodes": visited,
                }

            pdpa_payload = {
                "turn_id": turn_id,
                "raw_text": raw,
                "masked_text": gw.masked_prompt,
                "findings": [f.model_dump() for f in gw.findings],
                "gateway_mode": gw.gateway_mode,
                "gateway_action": gw.gateway_action,
                "audit_hash": gw.audit_hash,
                "crm_rehydrated": bool((state.get("tool_outputs") or {}).get("crm_rehydrated", False)),
                "rehydrated_fields": (state.get("tool_outputs") or {}).get("rehydrated_fields", []),
                "cost_thb": gw.cost_thb,
            }
            budget = self.store.get_budget_status()
            self.obs.emit_turn_to_langfuse(sid, turn_id, state.get("intent") or "", gw.cost_thb, citations)
            visited = self._append_node(state, "response_composer", {"cost_thb": gw.cost_thb, "gateway_mode": gw.gateway_mode})
            self._emit(sid, "pdpa_diff", pdpa_payload)
            self._emit(sid, "cost_update", budget.model_dump())
            self._emit(
                sid,
                "assistant_message",
                {
                    "content": gw.text or draft,
                    "flex_cards": state.get("flex_messages") or [],
                    "citations": citations,
                    "degraded": False,
                },
            )
            return {
                "pdpa_diff": pdpa_payload,
                "assistant_reply": gw.text or draft,
                "cost_thb": gw.cost_thb,
                "gateway_audit_hash": gw.audit_hash,
                "visited_nodes": visited,
            }
