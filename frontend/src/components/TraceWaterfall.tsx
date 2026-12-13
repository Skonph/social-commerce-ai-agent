"use client";

import React from "react";
import type { TraceSpan } from "@/lib/types";
import { Activity, ExternalLink, FileCheck2 } from "lucide-react";

interface Props {
  spans: TraceSpan[];
  langfuseEnabled: boolean;
}

export function TraceWaterfall({ spans, langfuseEnabled }: Props) {
  const maxDuration = Math.max(1, ...spans.map((s) => s.duration_ms));

  return (
    <div className="scrollbar-thin flex h-full flex-col gap-2.5 overflow-y-auto pr-1">
      <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/75 px-3 py-2">
        <div className="flex items-center gap-2 text-xs font-bold text-white">
          <Activity className="h-4 w-4 text-cyan-400" />
          <span>OpenTelemetry Live Span Waterfall ({spans.length} spans)</span>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
            langfuseEnabled ? "bg-emerald-500/20 text-emerald-300" : "bg-slate-800 text-slate-300"
          }`}
        >
          {langfuseEnabled ? "Langfuse Export Active" : "Local OTel + SSE Stream"}
          <ExternalLink className="h-2.5 w-2.5" />
        </span>
      </div>

      {spans.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
          Run any scenario or send a buyer message to capture live OpenTelemetry node & tool spans.
        </div>
      ) : (
        <div className="space-y-1.5">
          {[...spans].reverse().map((s) => {
            const widthPct = Math.max(8, Math.min(100, (s.duration_ms / maxDuration) * 100));
            return (
              <div
                key={s.span_id}
                className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-cyan-300">{s.name}</span>
                  <span className="font-mono text-[11px] text-slate-300">{s.duration_ms.toFixed(2)} ms</span>
                </div>
                <div className="my-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                  <div className="h-full rounded-full bg-cyan-400" style={{ width: `${widthPct}%` }} />
                </div>
                {s.citations && s.citations.length > 0 && (
                  <div className="mt-1 flex flex-wrap items-center gap-1">
                    <FileCheck2 className="h-3 w-3 text-emerald-400" />
                    {s.citations.map((c) => (
                      <span
                        key={c}
                        className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-mono text-emerald-300"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                )}
                <div className="mt-1 text-[10px] font-mono text-slate-400 truncate">
                  {JSON.stringify(s.attributes)}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
