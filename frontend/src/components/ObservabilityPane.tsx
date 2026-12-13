"use client";

import React, { useState } from "react";
import type { FullConsoleState } from "@/lib/types";
import { GraphVisualizer } from "./GraphVisualizer";
import { PdpaCostInspector } from "./PdpaCostInspector";
import { TraceWaterfall } from "./TraceWaterfall";

interface Props {
  state: FullConsoleState;
  activeNodes: string[];
  busy: boolean;
  onHitlDecision: (decision: "approve_refund" | "approve_replacement" | "reject", note: string) => Promise<void>;
  onUpdateBudget: (params: { daily_cap_thb?: number; reset_spent?: boolean }) => Promise<void>;
}

export function ObservabilityPane({ state, activeNodes, busy, onHitlDecision, onUpdateBudget }: Props) {
  const [subTab, setSubTab] = useState<"graph" | "pdpa" | "otel">("graph");

  return (
    <div className="flex h-full flex-col rounded-2xl border border-slate-800 bg-slate-900/50 p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-white">FDE Live Observability & Owner Console</h2>
          <p className="text-[11px] text-slate-400">Real-time SSE LangGraph trace, PDPA gateway diff & THB FinOps</p>
        </div>
        <div className="flex rounded-xl bg-slate-950 p-1 ring-1 ring-slate-800">
          <button
            type="button"
            onClick={() => setSubTab("graph")}
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
              subTab === "graph" ? "bg-cyan-500 text-slate-950" : "text-slate-400 hover:text-white"
            }`}
          >
            Graph & HITL {state.session.hitl_status === "pending" ? "• 1" : ""}
          </button>
          <button
            type="button"
            onClick={() => setSubTab("pdpa")}
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
              subTab === "pdpa" ? "bg-emerald-500 text-slate-950" : "text-slate-400 hover:text-white"
            }`}
          >
            PDPA & THB Cap
          </button>
          <button
            type="button"
            onClick={() => setSubTab("otel")}
            className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
              subTab === "otel" ? "bg-indigo-500 text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            OTel / Langfuse ({state.trace_spans.length})
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1">
        {subTab === "graph" && (
          <GraphVisualizer
            session={state.session}
            messages={state.messages}
            orders={state.orders}
            activeNodes={activeNodes}
            busy={busy}
            onHitlDecision={onHitlDecision}
          />
        )}
        {subTab === "pdpa" && (
          <PdpaCostInspector
            pdpaDiffs={state.pdpa_diffs}
            crmRecords={state.crm_records}
            budget={state.budget}
            gatewayInfo={state.gateway}
            onUpdateBudget={onUpdateBudget}
          />
        )}
        {subTab === "otel" && (
          <TraceWaterfall spans={state.trace_spans} langfuseEnabled={state.gateway.langfuse_enabled} />
        )}
      </div>
    </div>
  );
}
