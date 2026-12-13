import type { FullConsoleState } from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const msg = await res.text();
    throw new Error(`API ${res.status}: ${msg}`);
  }
  return res.json() as Promise<T>;
}

export function createSession(resetOrders = true): Promise<FullConsoleState> {
  return jsonFetch<FullConsoleState>("/api/sessions", {
    method: "POST",
    body: JSON.stringify({ reset_orders: resetOrders }),
  });
}

export function fetchSessionState(sessionId: string): Promise<FullConsoleState> {
  return jsonFetch<FullConsoleState>(`/api/sessions/${sessionId}/state`);
}

export function postTikTokComment(sessionId: string, commentText: string, handle = "@nook_bkk") {
  return jsonFetch<{
    session_id: string;
    public_comment_reply: string;
    dm_reply: string;
    handoff_token?: string;
  }>("/api/webhooks/tiktok/comment", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, comment_text: commentText, handle }),
  });
}

export function postTikTokDm(sessionId: string, messageText: string, handle = "@nook_bkk") {
  return jsonFetch("/api/webhooks/tiktok/dm", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, message_text: messageText, handle }),
  });
}

export function executeLineHandoff(sessionId: string, handoffToken: string) {
  return jsonFetch<FullConsoleState>(`/api/sessions/${sessionId}/handoff`, {
    method: "POST",
    body: JSON.stringify({ handoff_token: handoffToken, line_user_id: "U_line_nook_001" }),
  });
}

export function postLineMessage(
  sessionId: string,
  messageText: string,
  opts?: { order_id?: string; attachment_type?: "slip" | "damage_photo"; attachment_ref?: string }
) {
  return jsonFetch("/api/webhooks/line", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      line_user_id: "U_line_nook_001",
      message_text: messageText,
      ...opts,
    }),
  });
}

export function uploadBankSlip(
  sessionId: string,
  params: { preset_slip?: string; file?: File; order_id?: string; note?: string }
) {
  const form = new FormData();
  form.append("session_id", sessionId);
  form.append("order_id", params.order_id || "ORD-SG-1001");
  form.append("customer_note", params.note || "ส่งสลิปโอนเงินค่ะ");
  if (params.preset_slip) {
    form.append("preset_slip", params.preset_slip);
  }
  if (params.file) {
    form.append("file", params.file);
  }
  return jsonFetch("/api/webhooks/line/slip", {
    method: "POST",
    body: form,
  });
}

export function uploadDamagePhoto(sessionId: string, orderId = "ORD-SG-1003", note?: string) {
  const form = new FormData();
  form.append("session_id", sessionId);
  form.append("order_id", orderId);
  form.append("photo_ref", "broken_serum_pump_01.jpg");
  form.append("note", note || "ขวดเซรั่มหัวปั๊มแตกตอนเปิดกล่อง ส่งรูปมาขอเปลี่ยนขวดใหม่ค่ะ");
  return jsonFetch("/api/webhooks/line/damage-photo", {
    method: "POST",
    body: form,
  });
}

export function triggerCourierDelay(sessionId: string, orderId = "ORD-SG-1002", delayHours = 28) {
  return jsonFetch("/api/webhooks/logistics/delay", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, order_id: orderId, delay_hours: delayHours }),
  });
}

export function submitHitlDecision(
  sessionId: string,
  decision: "approve_refund" | "approve_replacement" | "reject",
  ownerNote: string
) {
  return jsonFetch(`/api/hitl/${sessionId}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision, owner_note: ownerNote }),
  });
}

export function updateShopBudget(params: { daily_cap_thb?: number; reset_spent?: boolean }) {
  return jsonFetch("/api/admin/shop-budget", {
    method: "POST",
    body: JSON.stringify(params),
  });
}
