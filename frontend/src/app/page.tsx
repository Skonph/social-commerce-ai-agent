"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  API_BASE,
  createSession,
  executeLineHandoff,
  fetchSessionState,
  postLineMessage,
  postTikTokComment,
  postTikTokDm,
  submitHitlDecision,
  triggerCourierDelay,
  updateShopBudget,
  uploadBankSlip,
  uploadDamagePhoto,
} from "@/lib/api";
import type { FullConsoleState } from "@/lib/types";
import { ChannelSimulator } from "@/components/ChannelSimulator";
import { ObservabilityPane } from "@/components/ObservabilityPane";
import { RefreshCw, Shield, Sparkles, Wifi } from "lucide-react";

export default function HomePage() {
  const [state, setState] = useState<FullConsoleState | null>(null);
  const [channelTab, setChannelTab] = useState<"tiktok" | "line">("tiktok");
  const [activeNodes, setActiveNodes] = useState<string[]>([]);
  const [sseConnected, setSseConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const initDemo = useCallback(async () => {
    try {
      setErrorMsg(null);
      setBusy(true);
      const fresh = await createSession(true);
      setState(fresh);
      setChannelTab("tiktok");
      setActiveNodes([]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void initDemo();
  }, [initDemo]);

  const refreshState = useCallback(async (sid: string) => {
    const latest = await fetchSessionState(sid);
    setState(latest);
  }, []);

  // Live SSE Subscription for Graph Nodes, PDPA Diffs, Cost Meter, Proactive Alerts & OTel Spans
  useEffect(() => {
    const sid = state?.session?.session_id;
    if (!sid) return;
    const es = new EventSource(`${API_BASE}/api/sessions/${sid}/stream`);
    es.addEventListener("connected", () => setSseConnected(true));
    es.addEventListener("graph_node", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data);
        if (Array.isArray(parsed?.data?.visited)) {
          setActiveNodes(parsed.data.visited);
        }
      } catch {
        // ignore parse edge
      }
    });
    const refreshEvents = ["assistant_message", "hitl_interrupt", "hitl_resolved", "proactive_alert", "channel_handoff"];
    refreshEvents.forEach((evtName) => {
      es.addEventListener(evtName, () => {
        void refreshState(sid);
      });
    });
    es.onerror = () => {
      setSseConnected(false);
    };
    return () => {
      es.close();
      setSseConnected(false);
    };
  }, [state?.session?.session_id, refreshState]);

  const withBusy = async (fn: (sid: string) => Promise<void>) => {
    if (!state?.session?.session_id) return;
    setBusy(true);
    setErrorMsg(null);
    setActiveNodes([]);
    try {
      await fn(state.session.session_id);
      await refreshState(state.session.session_id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  // One-Click Scenario Presets (6 Core FDE Journeys)
  const runPreset = async (presetId: string) => {
    await withBusy(async (sid) => {
      if (presetId === "tiktok_handoff") {
        setChannelTab("tiktok");
        const res = await postTikTokComment(sid, "สนใจ serum 50ml ค่ะ ราคาเท่าไหร่");
        if (res.handoff_token) {
          await executeLineHandoff(sid, res.handoff_token);
          setChannelTab("line");
        }
      } else if (presetId === "bundle_math") {
        setChannelTab("line");
        await postLineMessage(sid, "Why shouldn't I buy Brand X for 200 THB less? ขอเทียบกับเซต Serum + UV Duo ด้วยค่ะ");
      } else if (presetId === "pdpa_slip") {
        setChannelTab("line");
        await postLineMessage(
          sid,
          "จัดส่งที่ 99/12 ซอยสุขุมวิท 55 เขตวัฒนา กรุงเทพฯ 10110 โทร 081-234-5678 บัญชีคืนเงิน 123-4-56789-0"
        );
        await uploadBankSlip(sid, { preset_slip: "valid_990", order_id: "ORD-SG-1001" });
      } else if (presetId === "slip_edge") {
        setChannelTab("line");
        await uploadBankSlip(sid, { preset_slip: "underpaid_590", order_id: "ORD-SG-1001" });
        await uploadBankSlip(sid, { preset_slip: "fake_tampered", order_id: "ORD-SG-1001" });
      } else if (presetId === "proactive_delay") {
        setChannelTab("line");
        await postLineMessage(sid, "เช็คสถานะพัสดุ ORD-SG-1002 ถึงไหนแล้วคะ", { order_id: "ORD-SG-1002" });
        await triggerCourierDelay(sid, "ORD-SG-1002", 28);
      } else if (presetId === "hitl_damage") {
        setChannelTab("line");
        await uploadDamagePhoto(sid, "ORD-SG-1003", "ขวดเซรั่ม ORD-SG-1003 หัวปั๊มแตกตอนเปิดกล่อง ขอเปลี่ยนชิ้นใหม่ค่ะ");
      } else if (presetId === "budget_degrade") {
        setChannelTab("line");
        await updateShopBudget({ daily_cap_thb: 0 });
        await postLineMessage(sid, "เซรั่ม 50ml คุ้มป่าวคะ ใช้ได้กี่วัน ราคาเท่าไหร่");
      }
    });
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      {/* Top FDE Header + Status Bar + 1-Click Scenario Toolbar */}
      <header className="border-b border-slate-800 bg-slate-900/90 px-4 py-2.5">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-500 text-slate-950 shadow">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-white">
                SiamGlow Studio — Omnichannel Social-Commerce Value &amp; Trust AI Agent
              </h1>
              <p className="text-[11px] text-slate-400">
                LangGraph HITL + Deterministic Decimal Math + OTel/Langfuse + <code className="text-emerald-300">thai-ai-gateway v1.4.1</code>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium ${
                state?.gateway.live_reachable
                  ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                  : "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/30"
              }`}
            >
              <Shield className="h-3 w-3" />
              {state?.gateway.live_reachable ? "thai-ai-gateway v1.4.1 LIVE" : "PDPA Parity Mode"}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium ${
                sseConnected ? "bg-emerald-500/15 text-emerald-300" : "bg-slate-800 text-slate-400"
              }`}
            >
              <Wifi className="h-3 w-3" /> SSE {sseConnected ? "Live" : "Sync"}
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={initDemo}
              className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1 font-semibold text-white hover:bg-slate-700 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${busy ? "animate-spin" : ""}`} /> Reset Demo
            </button>
          </div>
        </div>

        {/* 1-Click Scenario Presets */}
        <div className="mx-auto mt-2.5 flex max-w-[1600px] flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">
            1-Click Scenarios:
          </span>
          {[
            { id: "tiktok_handoff", label: "1. TikTok → LINE Handoff" },
            { id: "bundle_math", label: "2. Bundle vs Brand X" },
            { id: "pdpa_slip", label: "3. PDPA + Valid Slip" },
            { id: "slip_edge", label: "4. Underpaid/Fake Slip" },
            { id: "proactive_delay", label: "5. Proactive Delay" },
            { id: "hitl_damage", label: "6. Damaged Item HITL" },
            { id: "budget_degrade", label: "7. THB Cap Fallback" },
          ].map((p) => (
            <button
              key={p.id}
              type="button"
              disabled={busy || !state}
              onClick={() => runPreset(p.id)}
              className="rounded-lg border border-slate-700/80 bg-slate-950 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:border-cyan-400 hover:text-cyan-300 disabled:opacity-50"
            >
              {p.label}
            </button>
          ))}
        </div>
      </header>

      {errorMsg && (
        <div className="mx-auto mt-2 w-full max-w-[1600px] px-4">
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
            Error: {errorMsg}
          </div>
        </div>
      )}

      {/* Main Split-Screen Workspace */}
      <main className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-3 p-3 lg:grid-cols-12 lg:h-[calc(100vh-105px)]">
        {!state ? (
          <div className="col-span-12 flex items-center justify-center text-sm text-slate-400">
            Connecting to Social-Commerce Agent backend ({API_BASE})...
          </div>
        ) : (
          <>
            <section className="min-h-[540px] lg:col-span-5 lg:h-full">
              <ChannelSimulator
                activeTab={channelTab}
                onTabChange={setChannelTab}
                session={state.session}
                messages={state.messages}
                orders={state.orders}
                busy={busy}
                onPostComment={async (comment) => {
                  await withBusy(async (sid) => {
                    await postTikTokComment(sid, comment);
                  });
                }}
                onSendDm={async (dm) => {
                  await withBusy(async (sid) => {
                    await postTikTokDm(sid, dm);
                  });
                }}
                onHandoffToLine={async (token) => {
                  await withBusy(async (sid) => {
                    await executeLineHandoff(sid, token);
                    setChannelTab("line");
                  });
                }}
                onSendLineText={async (msg, orderId) => {
                  await withBusy(async (sid) => {
                    await postLineMessage(sid, msg, { order_id: orderId });
                  });
                }}
                onUploadSlip={async (params) => {
                  await withBusy(async (sid) => {
                    await uploadBankSlip(sid, params);
                  });
                }}
                onUploadDamagePhoto={async (orderId) => {
                  await withBusy(async (sid) => {
                    await uploadDamagePhoto(sid, orderId);
                  });
                }}
                onTriggerDelay={async (orderId) => {
                  await withBusy(async (sid) => {
                    await triggerCourierDelay(sid, orderId);
                  });
                }}
              />
            </section>

            <section className="min-h-[540px] lg:col-span-7 lg:h-full">
              <ObservabilityPane
                state={state}
                activeNodes={activeNodes}
                busy={busy}
                onHitlDecision={async (decision, note) => {
                  await withBusy(async (sid) => {
                    await submitHitlDecision(sid, decision, note);
                  });
                }}
                onUpdateBudget={async (params) => {
                  await withBusy(async () => {
                    await updateShopBudget(params);
                  });
                }}
              />
            </section>
          </>
        )}
      </main>
    </div>
  );
}
