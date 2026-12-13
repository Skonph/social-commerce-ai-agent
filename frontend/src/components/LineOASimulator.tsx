"use client";

import React, { useRef, useState } from "react";
import type { ChatMessage, OrderRecord, SessionState } from "@/lib/types";
import { FlexMessageCard } from "./FlexMessageCard";
import { Camera, FileUp, Receipt, Send, ShieldCheck, Truck } from "lucide-react";

interface Props {
  session: SessionState;
  messages: ChatMessage[];
  orders: OrderRecord[];
  busy: boolean;
  onSendLineText: (text: string, orderId?: string) => Promise<void>;
  onUploadSlip: (params: { preset_slip?: string; file?: File; order_id?: string }) => Promise<void>;
  onUploadDamagePhoto: (orderId?: string) => Promise<void>;
  onTriggerDelay: (orderId?: string) => Promise<void>;
}

export function LineOASimulator({
  session,
  messages,
  orders,
  busy,
  onSendLineText,
  onUploadSlip,
  onUploadDamagePhoto,
  onTriggerDelay,
}: Props) {
  const [text, setText] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);

  const lineMessages = messages.filter((m) => m.channel === "line_oa");
  const activeOrder = orders.find((o) => o.order_id === "ORD-SG-1001");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || busy) return;
    const val = text.trim();
    setText("");
    await onSendLineText(val);
  };

  const handleFlexAction = async (action: string) => {
    if (action === "checkout_promptpay") {
      await onSendLineText("ขอ PromptPay QR ชำระเงินออเดอร์ ORD-SG-1001 ค่ะ", "ORD-SG-1001");
    } else if (action === "upload_valid_slip") {
      await onUploadSlip({ preset_slip: "valid_990", order_id: "ORD-SG-1001" });
    } else if (action === "show_promptpay_qr") {
      await onSendLineText("ขอยอดโอนพร้อมเพย์ค่ะ", "ORD-SG-1001");
    }
  };

  return (
    <div className="flex h-full flex-col rounded-2xl border border-slate-800 bg-slate-900/75 overflow-hidden">
      {/* Authentic LINE OA Header */}
      <div className="flex items-center justify-between bg-[#06C755]/20 border-b border-[#06C755]/30 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[#06C755] text-xs font-bold text-slate-950">
            LINE
          </div>
          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold text-white">
              <span>SiamGlow Studio Official</span>
              <ShieldCheck className="h-3.5 w-3.5 text-[#06C755]" />
            </div>
            <div className="text-[10px] text-emerald-200/80">
              Identity: {session.customer_id} {session.line_user_id ? `• ${session.line_user_id}` : "• TikTok Linked"}
            </div>
          </div>
        </div>
        {activeOrder && (
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
              activeOrder.status === "PAID"
                ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                : "bg-amber-500/20 text-amber-300 ring-1 ring-amber-500/40"
            }`}
          >
            #ORD-SG-1001: {activeOrder.status}
          </span>
        )}
      </div>

      {/* Chat Stream */}
      <div className="scrollbar-thin flex-1 space-y-3 overflow-y-auto bg-slate-950/60 p-3">
        {lineMessages.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
            LINE OA chat is ready. Ask a question in Thai/EN, upload a bank slip, or use a preset above!
          </div>
        ) : (
          lineMessages.map((m) => (
            <div
              key={m.id}
              className={`flex flex-col ${
                m.role === "user" ? "items-end" : m.role === "system" ? "items-center" : "items-start"
              }`}
            >
              <div
                className={`max-w-[90%] rounded-2xl px-3 py-2 text-xs leading-relaxed ${
                  m.role === "user"
                    ? "bg-[#06C755] font-medium text-slate-950"
                    : m.role === "system"
                      ? "border border-emerald-500/30 bg-emerald-950/40 text-emerald-200 text-[11px]"
                      : "border border-slate-700/80 bg-slate-800/95 text-slate-100"
                }`}
              >
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.citations && m.citations.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {m.citations.map((c) => (
                      <span
                        key={c}
                        className="rounded bg-slate-900/90 px-1.5 py-0.5 text-[10px] font-mono text-cyan-300 ring-1 ring-cyan-500/30"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                )}
                {m.flex_cards?.map((card, idx) => (
                  <FlexMessageCard key={idx} card={card} onAction={handleFlexAction} />
                ))}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Multimodal Action Bar (Slips, Damage Photo, Courier Delay) */}
      <div className="border-t border-slate-800 bg-slate-900/90 px-2.5 py-2">
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          <input
            ref={fileRef}
            type="file"
            accept="image/*,.json"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadSlip({ file, order_id: "ORD-SG-1001" });
              e.target.value = "";
            }}
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => onUploadSlip({ preset_slip: "valid_990", order_id: "ORD-SG-1001" })}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30 hover:bg-emerald-500/25 disabled:opacity-50"
          >
            <Receipt className="h-3 w-3" /> Valid Slip (990฿)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onUploadSlip({ preset_slip: "underpaid_590", order_id: "ORD-SG-1001" })}
            className="rounded-lg bg-amber-500/15 px-2 py-1 text-[11px] text-amber-300 ring-1 ring-amber-500/30 hover:bg-amber-500/25 disabled:opacity-50"
          >
            Underpaid (590฿)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onUploadSlip({ preset_slip: "duplicate_ref", order_id: "ORD-SG-1001" })}
            className="rounded-lg bg-slate-800 px-2 py-1 text-[11px] text-slate-300 ring-1 ring-slate-700 hover:bg-slate-700 disabled:opacity-50"
          >
            Dup Ref
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onUploadSlip({ preset_slip: "fake_tampered", order_id: "ORD-SG-1001" })}
            className="rounded-lg bg-rose-500/15 px-2 py-1 text-[11px] text-rose-300 ring-1 ring-rose-500/30 hover:bg-rose-500/25 disabled:opacity-50"
          >
            Fake Slip
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => fileRef.current?.click()}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            <FileUp className="h-3 w-3" /> File
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onUploadDamagePhoto("ORD-SG-1003")}
            className="inline-flex items-center gap-1 rounded-lg bg-indigo-500/15 px-2 py-1 text-[11px] font-medium text-indigo-300 ring-1 ring-indigo-500/30 hover:bg-indigo-500/25 disabled:opacity-50"
          >
            <Camera className="h-3 w-3" /> Damage Photo
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onTriggerDelay("ORD-SG-1002")}
            className="inline-flex items-center gap-1 rounded-lg bg-rose-500/20 px-2 py-1 text-[11px] font-medium text-rose-200 ring-1 ring-rose-500/40 hover:bg-rose-500/30 disabled:opacity-50"
          >
            <Truck className="h-3 w-3" /> Delay Alert
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex items-center gap-2">
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="พิมพ์ข้อความ LINE OA เช่น เซรั่ม 50ml คุ้มป่าว / ส่งที่ 99/12 สุขุมวิท 55 โทร 081-234-5678..."
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-[#06C755] focus:outline-none"
          />
          <button
            type="submit"
            disabled={busy || !text.trim()}
            className="inline-flex items-center gap-1 rounded-lg bg-[#06C755] px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" /> Send
          </button>
        </form>
      </div>
    </div>
  );
}
