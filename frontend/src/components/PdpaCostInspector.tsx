"use client";

import React, { useState } from "react";
import type { BudgetStatus, CrmRecord, PdpaDiff } from "@/lib/types";
import { Database, DollarSign, Lock, RotateCcw, ShieldAlert, ShieldCheck } from "lucide-react";

interface Props {
  pdpaDiffs: PdpaDiff[];
  crmRecords: CrmRecord[];
  budget: BudgetStatus;
  gatewayInfo: { mode: string; live_reachable: boolean; url: string };
  onUpdateBudget: (params: { daily_cap_thb?: number; reset_spent?: boolean }) => Promise<void>;
}

export function PdpaCostInspector({ pdpaDiffs, crmRecords, budget, gatewayInfo, onUpdateBudget }: Props) {
  const [capInput, setCapInput] = useState(String(budget.daily_cap_thb));
  const latestDiff = pdpaDiffs[0];

  return (
    <div className="scrollbar-thin flex h-full flex-col gap-3 overflow-y-auto pr-1">
      {/* Shop THB Budget Cap Meter */}
      <div
        className={`rounded-xl border p-3 ${
          budget.degraded ? "border-rose-500/60 bg-rose-950/35" : "border-slate-800 bg-slate-900/75"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-bold text-white">
            <DollarSign className="h-4 w-4 text-emerald-400" />
            <span>Per-Shop THB Token Budget Guardrail (`thai-ai-gateway v1.3.0`)</span>
          </div>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
              budget.degraded ? "bg-rose-500/30 text-rose-200" : "bg-emerald-500/20 text-emerald-300"
            }`}
          >
            {budget.degraded ? "DEGRADED TEMPLATE MODE (0.00฿/turn)" : `ACTIVE • ${gatewayInfo.mode}`}
          </span>
        </div>

        <div className="mt-2.5 flex items-center justify-between text-xs">
          <span className="text-slate-300">
            Spent Today: <strong>{budget.spent_today_thb.toFixed(4)} THB</strong> / Cap{" "}
            <strong>{budget.daily_cap_thb.toFixed(2)} THB</strong>
          </span>
          <span className="text-[11px] text-slate-400">
            Turns: {budget.turns_count} (Degraded: {budget.degraded_turns_count})
          </span>
        </div>
        <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full transition-all ${budget.degraded ? "bg-rose-500" : "bg-emerald-500"}`}
            style={{ width: `${Math.min(100, budget.utilization_pct)}%` }}
          />
        </div>

        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <input
            type="number"
            step="0.5"
            min="0"
            value={capInput}
            onChange={(e) => setCapInput(e.target.value)}
            className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white"
          />
          <button
            type="button"
            onClick={() => onUpdateBudget({ daily_cap_thb: Number(capInput) || 0 })}
            className="rounded-lg bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
          >
            Set Cap (THB)
          </button>
          <button
            type="button"
            onClick={() => {
              setCapInput("0");
              onUpdateBudget({ daily_cap_thb: 0 });
            }}
            className="rounded-lg bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-200 ring-1 ring-rose-500/30 hover:bg-rose-500/30"
          >
            Trigger Cap Exhausted (0฿)
          </button>
          <button
            type="button"
            onClick={() => {
              setCapInput("50");
              onUpdateBudget({ daily_cap_thb: 50, reset_spent: true });
            }}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/30"
          >
            <RotateCcw className="h-3 w-3" /> Reset 50฿
          </button>
        </div>
      </div>

      {/* Side-by-Side Raw vs PDPA-Masked Payload Diff */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-xs font-bold text-white">
            <Lock className="h-3.5 w-3.5 text-cyan-400" />
            <span>Thai PDPA Redaction Diff (Before External LLM Call)</span>
          </div>
          {latestDiff && (
            <span className="font-mono text-[10px] text-slate-400">
              CCA Sec. 26 Hash: {latestDiff.audit_hash.slice(0, 14)}…
            </span>
          )}
        </div>

        {!latestDiff ? (
          <div className="rounded-lg border border-dashed border-slate-800 p-3 text-xs text-slate-400">
            Send a message containing Thai phone (`081-234-5678`), National ID, Bank Account, or Sukhumvit address to inspect live PDPA masking.
          </div>
        ) : (
          <div className="space-y-2.5">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <div className="rounded-lg border border-rose-500/30 bg-rose-950/20 p-2.5">
                <div className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase text-rose-300">
                  <ShieldAlert className="h-3 w-3" /> Raw Buyer Message (Backend Vault Only)
                </div>
                <p className="whitespace-pre-wrap text-xs text-rose-100">{latestDiff.raw_text}</p>
              </div>
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 p-2.5">
                <div className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase text-emerald-300">
                  <ShieldCheck className="h-3 w-3" /> Masked Payload Sent to LLM (`thai-ai-gateway`)
                </div>
                <p className="whitespace-pre-wrap text-xs text-emerald-100">{latestDiff.masked_text}</p>
              </div>
            </div>

            {latestDiff.findings.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {latestDiff.findings.map((f, idx) => (
                  <span
                    key={idx}
                    className="rounded-md bg-slate-950 px-2 py-1 text-[10px] font-mono text-amber-300 ring-1 ring-amber-500/30"
                  >
                    {f.entity_type}: {f.masked_value} ({f.action})
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* CRM Re-Hydration Vault Log */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-3">
        <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-white">
          <Database className="h-3.5 w-3.5 text-indigo-400" />
          <span>CRM-Only Re-Hydration Ledger (`crm_records`)</span>
        </div>
        {crmRecords.length === 0 ? (
          <p className="text-[11px] text-slate-400">
            Re-hydration triggers ONLY when a verified payment writes customer delivery data into SQLite CRM.
          </p>
        ) : (
          <div className="space-y-1.5">
            {crmRecords.slice(0, 3).map((r) => (
              <div key={r.id} className="rounded-lg border border-indigo-500/30 bg-indigo-950/25 p-2 text-[11px]">
                <div className="flex justify-between font-semibold text-indigo-200">
                  <span>Order #{r.order_id} Re-Hydrated</span>
                  <span>{r.created_at.slice(0, 19)}</span>
                </div>
                <pre className="mt-1 overflow-x-auto text-[10px] text-slate-300">
                  {JSON.stringify(r.rehydrated_data, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
