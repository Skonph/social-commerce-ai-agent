"use client";

import React from "react";
import type { ChatMessage, OrderRecord, SessionState } from "@/lib/types";
import { LineOASimulator } from "./LineOASimulator";
import { TikTokSimulator } from "./TikTokSimulator";

interface Props {
  activeTab: "tiktok" | "line";
  onTabChange: (tab: "tiktok" | "line") => void;
  session: SessionState;
  messages: ChatMessage[];
  orders: OrderRecord[];
  busy: boolean;
  onPostComment: (comment: string) => Promise<void>;
  onSendDm: (text: string) => Promise<void>;
  onHandoffToLine: (token: string) => Promise<void>;
  onSendLineText: (text: string, orderId?: string) => Promise<void>;
  onUploadSlip: (params: { preset_slip?: string; file?: File; order_id?: string }) => Promise<void>;
  onUploadDamagePhoto: (orderId?: string) => Promise<void>;
  onTriggerDelay: (orderId?: string) => Promise<void>;
}

export function ChannelSimulator(props: Props) {
  return (
    <div className="flex h-full flex-col rounded-2xl border border-slate-800 bg-slate-900/50 p-3">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-white">Customer Channel Simulator</h2>
          <p className="text-[11px] text-slate-400">Omnichannel Identity carries seamlessly across TikTok DM → LINE OA</p>
        </div>
        <div className="flex rounded-xl bg-slate-950 p-1 ring-1 ring-slate-800">
          <button
            type="button"
            onClick={() => props.onTabChange("tiktok")}
            className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${
              props.activeTab === "tiktok" ? "bg-pink-500 text-white shadow" : "text-slate-400 hover:text-white"
            }`}
          >
            TikTok Video / DM
          </button>
          <button
            type="button"
            onClick={() => props.onTabChange("line")}
            className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${
              props.activeTab === "line" ? "bg-[#06C755] text-slate-950 shadow" : "text-slate-400 hover:text-white"
            }`}
          >
            LINE OA Mobile
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1">
        {props.activeTab === "tiktok" ? (
          <TikTokSimulator
            session={props.session}
            messages={props.messages}
            busy={props.busy}
            onPostComment={props.onPostComment}
            onSendDm={props.onSendDm}
            onHandoffToLine={props.onHandoffToLine}
          />
        ) : (
          <LineOASimulator
            session={props.session}
            messages={props.messages}
            orders={props.orders}
            busy={props.busy}
            onSendLineText={props.onSendLineText}
            onUploadSlip={props.onUploadSlip}
            onUploadDamagePhoto={props.onUploadDamagePhoto}
            onTriggerDelay={props.onTriggerDelay}
          />
        )}
      </div>
    </div>
  );
}
