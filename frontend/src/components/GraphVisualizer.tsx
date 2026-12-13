"use client";

import React, { useState } from "react";
import type { ChatMessage, OrderRecord, SessionState } from "@/lib/types";
import { AlertTriangle, CheckCircle2, Cpu, GitBranch, PauseCircle, XCircle } from "lucide-react";

interface Props {
  session: SessionState;
  messages: ChatMessage[];
  orders: OrderRecord[];
  activeNodes: string[];
  busy: boolean;
  onHitlDecision: (decision: "approve_refund" | "approve_replacement" | "reject", note: string) => Promise<void>;
}

const PIPELINE_NODES = [
  { id: "normalize_identity", label: "Identity Normalize" },
  { id: "pdpa_ingest_screen", label: "PDPA Ingest Mask" },
  { id: "budget_check", label: "THB Budget Gate" },
  { id: "intent_router", label: "Intent Router" },
  { id: "presale_value_math", label: "Decimal Pricing" },
  { id: "presale_rag_fit", label: "SKU Fit RAG" },
  { id: "presale_social_proof", label: "Review Proof" },
  { id: "payment_slip_verify", label: "Slip Verifier" },
  { id: "postsale_wismo", label: "WISMO Tracker" },
  { id: "postsale_return_triage", label: "Return Triage" },
  { id: "hitl_owner_approval", label: "HITL Interrupt" },
  { id: "budget_degraded_template", label: "0฿ Fallback" },
  { id: "response_composer", label: "Gateway Composer" },
];

export function GraphVisualizer({ session, messages, orders, activeNodes, busy, onHitlDecision }: Props) {
  const [ownerNote, setOwnerNote] = useState("Approved express replacement — damaged seal verified");

  const latestAssistant = [...messages]
    .reverse()
    .find((m) => m.role === "assistant" && Array.isArray(m.metadata?.visited_nodes));
  const visitedList: string[] =
    activeNodes.length > 0
      ? activeNodes
      : ((latestAssistant?.metadata?.visited_nodes as string[] | undefined) ?? []);

  return (
    <div className="scrollbar-thin flex h-full flex-col gap-3 overflow-y-auto pr-1">
      {/* Owner HITL Interrupt Banner */}
      {session.hitl_status === "pending" && (
        <div className="rounded-xl border-2 border-amber-400/70 bg-amber-950/40 p-3.5 shadow-lg">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-bold text-amber-200">
              <PauseCircle className="h-4 w-4 text-amber-400 animate-pulse" />
              <span>LangGraph Paused at `hitl_owner_approval` (`interrupt()`)</span>
            </div>
            <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-300">
              Awaiting Owner Decision
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-200">
            Order <strong>#{String(session.hitl_payload?.order_id || "ORD-SG-1003")}</strong> —{" "}
            {String(session.hitl_payload?.sku_summary || "SiamGlow Serum 50ml")} • Delivered{" "}
            {String(session.hitl_payload?.delivered_days_ago ?? 2)} days ago (Within 7-Day Window) • Evidence:{" "}
            <code className="rounded bg-slate-900 px-1 py-0.5 text-cyan-300">
              {String(session.hitl_payload?.photo_ref || "broken_pump_evidence.jpg")}
            </code>
          </p>
          <input
            type="text"
            value={ownerNote}
            onChange={(e) => setOwnerNote(e.target.value)}
            placeholder="Optional owner decision note..."
            className="mt-2.5 w-full rounded-lg border border-amber-500/30 bg-slate-950 px-2.5 py-1.5 text-xs text-white focus:border-amber-400 focus:outline-none"
          />
          <div className="mt-2.5 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => onHitlDecision("approve_replacement", ownerNote)}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" /> Approve Free Replacement
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onHitlDecision("approve_refund", ownerNote)}
              className="inline-flex items-center gap-1 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
            >
              Approve 990฿ Refund
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onHitlDecision("reject", ownerNote)}
              className="inline-flex items-center gap-1 rounded-lg bg-rose-500/80 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
            >
              <XCircle className="h-3.5 w-3.5" /> Reject Claim
            </button>
          </div>
        </div>
      )}

      {/* LangGraph Node Grid */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-white">
            <GitBranch className="h-3.5 w-3.5 text-cyan-400" />
            <span>Stateful LangGraph Pipeline (`SqliteSaver`)</span>
          </div>
          <span className="text-[10px] text-slate-400">
            Visited: {visitedList.length > 0 ? visitedList.join(" → ") : "Idle"}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
          {PIPELINE_NODES.map((n) => {
            const isPausedHere = session.hitl_status === "pending" && n.id === "hitl_owner_approval";
            const isVisited = visitedList.includes(n.id);
            return (
              <div
                key={n.id}
                className={`rounded-lg border px-2.5 py-1.5 text-[11px] transition ${
                  isPausedHere
                    ? "border-amber-400 bg-amber-500/20 font-semibold text-amber-200"
                    : isVisited
                      ? "border-emerald-500/50 bg-emerald-500/15 font-medium text-emerald-200"
                      : "border-slate-800 bg-slate-950/60 text-slate-500"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate">{n.label}</span>
                  {isPausedHere ? (
                    <AlertTriangle className="h-3 w-3 shrink-0 text-amber-400" />
                  ) : isVisited ? (
                    <Cpu className="h-3 w-3 shrink-0 text-emerald-400" />
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Live Orders & State Machine Table */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-3">
        <h3 className="mb-2 text-xs font-semibold text-white">Order & Logistics State Machine (SQLite)</h3>
        <div className="space-y-1.5">
          {orders.map((o) => (
            <div
              key={o.order_id}
              className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-2 text-xs"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2 font-medium text-slate-100">
                  <span className="font-mono text-cyan-300">{o.order_id}</span>
                  <span className="truncate text-[11px] text-slate-400">{o.sku_summary}</span>
                </div>
                <div className="text-[10px] text-slate-500">
                  {o.courier} {o.tracking_no ? `• ${o.tracking_no}` : ""} • {o.tracking_stage}
                </div>
              </div>
              <div className="shrink-0 text-right">
                <span
                  className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    o.status === "PAID" || o.status === "REPLACEMENT_APPROVED" || o.status === "REFUND_APPROVED"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : o.status === "DELAYED" || o.status === "RETURN_PENDING_OWNER"
                        ? "bg-amber-500/20 text-amber-300"
                        : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {o.status}
                </span>
                <div className="mt-0.5 text-[10px] text-slate-400">{o.total_thb} ฿</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
