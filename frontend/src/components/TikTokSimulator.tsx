"use client";

import React, { useState } from "react";
import type { ChatMessage, SessionState } from "@/lib/types";
import { ArrowRightCircle, Heart, MessageCircle, Play, Send, Sparkles } from "lucide-react";

interface Props {
  session: SessionState;
  messages: ChatMessage[];
  busy: boolean;
  onPostComment: (comment: string) => Promise<void>;
  onSendDm: (text: string) => Promise<void>;
  onHandoffToLine: (token: string) => Promise<void>;
}

export function TikTokSimulator({ session, messages, busy, onPostComment, onSendDm, onHandoffToLine }: Props) {
  const [commentText, setCommentText] = useState("สนใจ");
  const [dmText, setDmText] = useState("");

  const tiktokMessages = messages.filter((m) => m.channel === "tiktok_dm" || m.channel === "tiktok_comment");

  const submitComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!commentText.trim() || busy) return;
    await onPostComment(commentText.trim());
  };

  const submitDm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dmText.trim() || busy) return;
    const val = dmText.trim();
    setDmText("");
    await onSendDm(val);
  };

  return (
    <div className="flex h-full flex-col gap-3">
      {/* Short-form Video Post Preview */}
      <div className="relative overflow-hidden rounded-2xl border border-slate-700/80 bg-gradient-to-br from-slate-900 via-fuchsia-950/35 to-cyan-950/30 p-3.5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-tr from-pink-500 to-cyan-400 text-slate-950 shadow">
              <Play className="h-5 w-5 fill-current" />
            </div>
            <div>
              <div className="flex items-center gap-1.5 text-xs font-semibold text-white">
                <span>@siamglow.studio</span>
                <span className="rounded bg-pink-500/20 px-1.5 py-0.5 text-[10px] text-pink-300">TikTok Shop / Reels</span>
              </div>
              <p className="mt-0.5 text-[11px] text-slate-300">
                เซรั่ม 50ml ใช้ได้ 105 ครั้ง เฉลี่ยแค่ 9.43 บ./ครั้ง! พิมพ์ &quot;สนใจ&quot; รับโปร + ลิงก์ LINE OA
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-slate-300">
            <Heart className="h-3.5 w-3.5 text-rose-400" /> 14.2k
          </div>
        </div>

        {/* Comment-to-DM Trigger Form */}
        <form onSubmit={submitComment} className="mt-3 flex flex-wrap items-center gap-1.5">
          <input
            type="text"
            value={commentText}
            onChange={(e) => setCommentText(e.target.value)}
            placeholder="Comment on video (e.g. สนใจ / PRICE / LINK)..."
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950/80 px-2.5 py-1.5 text-xs text-white placeholder-slate-500 focus:border-pink-400 focus:outline-none"
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => onPostComment("สนใจ")}
            className="rounded-lg bg-slate-800 px-2 py-1.5 text-[11px] text-pink-300 hover:bg-slate-700 disabled:opacity-50"
          >
            &quot;สนใจ&quot;
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onPostComment("PRICE")}
            className="rounded-lg bg-slate-800 px-2 py-1.5 text-[11px] text-cyan-300 hover:bg-slate-700 disabled:opacity-50"
          >
            &quot;PRICE&quot;
          </button>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1 rounded-lg bg-pink-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-pink-400 disabled:opacity-50"
          >
            <MessageCircle className="h-3.5 w-3.5" /> Comment
          </button>
        </form>
      </div>

      {/* 1-Tap Cross-Channel LINE Handoff Banner */}
      {session.pending_handoff_token && (
        <div className="flex items-center justify-between gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-3 py-2">
          <div className="text-[11px] text-emerald-200">
            <span className="font-semibold">Unified Handoff Ready:</span> Token{" "}
            <code className="rounded bg-slate-900 px-1 py-0.5 text-emerald-300">{session.pending_handoff_token}</code>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => onHandoffToLine(session.pending_handoff_token!)}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            Open in LINE OA <ArrowRightCircle className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* TikTok DM Drawer */}
      <div className="flex min-h-0 flex-1 flex-col rounded-2xl border border-slate-800 bg-slate-900/70">
        <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Sparkles className="h-3.5 w-3.5 text-pink-400" />
            TikTok In-App DM Drawer ({session.tiktok_handle || "@nook_bkk"})
          </div>
          <span className="text-[10px] text-slate-400">Customer: {session.customer_id}</span>
        </div>

        <div className="scrollbar-thin flex-1 space-y-2.5 overflow-y-auto p-3">
          {tiktokMessages.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
              Post a comment like <strong>&quot;สนใจ&quot;</strong> or <strong>&quot;PRICE&quot;</strong> above to trigger an automated TikTok DM reply.
            </div>
          ) : (
            tiktokMessages.map((m) => (
              <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                <div
                  className={`max-w-[88%] rounded-2xl px-3 py-2 text-xs leading-relaxed ${
                    m.role === "user"
                      ? "bg-pink-600 text-white"
                      : "border border-slate-700/70 bg-slate-800 text-slate-100"
                  }`}
                >
                  <div className="whitespace-pre-wrap">{m.content}</div>
                </div>
              </div>
            ))
          )}
        </div>

        <form onSubmit={submitDm} className="flex items-center gap-2 border-t border-slate-800 p-2.5">
          <input
            type="text"
            value={dmText}
            onChange={(e) => setDmText(e.target.value)}
            placeholder="Reply in TikTok DM..."
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={busy || !dmText.trim()}
            className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" /> Send
          </button>
        </form>
      </div>
    </div>
  );
}
