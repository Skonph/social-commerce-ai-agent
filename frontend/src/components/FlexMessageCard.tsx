"use client";

import React from "react";
import type { FlexCard } from "@/lib/types";
import { CheckCircle2, Clock, PackageCheck, QrCode, Sparkles, Tag } from "lucide-react";

interface Props {
  card: FlexCard;
  onAction?: (action: string) => void;
}

export function FlexMessageCard({ card, onAction }: Props) {
  const accentMap: Record<FlexCard["card_type"], string> = {
    product_value: "border-emerald-500/40 bg-emerald-950/30",
    bundle_quote: "border-cyan-500/40 bg-cyan-950/30",
    promptpay_qr: "border-sky-500/40 bg-sky-950/30",
    payment_receipt: "border-green-500/50 bg-green-950/40",
    tracking_status: "border-amber-500/40 bg-amber-950/25",
    delay_apology: "border-rose-500/50 bg-rose-950/35",
    return_resolution: "border-indigo-500/40 bg-indigo-950/30",
  };

  const iconMap: Record<FlexCard["card_type"], React.ReactNode> = {
    product_value: <Sparkles className="h-4 w-4 text-emerald-400" />,
    bundle_quote: <Tag className="h-4 w-4 text-cyan-400" />,
    promptpay_qr: <QrCode className="h-4 w-4 text-sky-400" />,
    payment_receipt: <CheckCircle2 className="h-4 w-4 text-green-400" />,
    tracking_status: <PackageCheck className="h-4 w-4 text-amber-400" />,
    delay_apology: <Clock className="h-4 w-4 text-rose-400" />,
    return_resolution: <CheckCircle2 className="h-4 w-4 text-indigo-400" />,
  };

  return (
    <div className={`mt-2 rounded-xl border p-3 text-xs shadow-sm ${accentMap[card.card_type]}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-white">
          {iconMap[card.card_type]}
          <span>{card.title}</span>
        </div>
        <span className="rounded bg-slate-900/80 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-300">
          LINE Flex
        </span>
      </div>
      {card.subtitle && <p className="mt-0.5 text-[11px] text-slate-300">{card.subtitle}</p>}

      {card.badges.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {card.badges.map((b, i) => (
            <span
              key={i}
              className="rounded-full bg-slate-900/75 px-2 py-0.5 text-[10px] font-medium text-emerald-300 ring-1 ring-white/10"
            >
              {b}
            </span>
          ))}
        </div>
      )}

      {card.card_type === "promptpay_qr" && (
        <div className="my-2 flex items-center justify-center rounded-lg bg-white p-2 text-slate-900">
          <div className="flex flex-col items-center gap-1">
            <QrCode className="h-14 w-14 text-sky-700" />
            <span className="text-[10px] font-bold tracking-wide text-sky-800">THAI QR PAYMENT • PROMPTPAY</span>
          </div>
        </div>
      )}

      <div className="mt-2 space-y-1 border-t border-white/10 pt-2">
        {card.rows.map((r, i) => (
          <div key={i} className="flex items-center justify-between gap-2">
            <span className="text-slate-400">{r.label}</span>
            <span className="text-right font-medium text-slate-100">{r.value}</span>
          </div>
        ))}
      </div>

      {card.highlight_text && (
        <div className="mt-2 rounded-md bg-slate-900/75 px-2.5 py-1.5 text-[11px] font-medium text-emerald-200">
          {card.highlight_text}
        </div>
      )}

      {card.cta_label && card.cta_action && onAction && (
        <button
          type="button"
          onClick={() => onAction(card.cta_action!)}
          className="mt-2 w-full rounded-lg bg-emerald-500 px-3 py-1.5 text-center text-[11px] font-semibold text-slate-950 transition hover:bg-emerald-400"
        >
          {card.cta_label}
        </button>
      )}
    </div>
  );
}
