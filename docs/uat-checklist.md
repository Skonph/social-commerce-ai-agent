# UAT & Compliance Verification Checklist

## Part A: Automated Regression Verification
Run the full unit + 12-scenario LangGraph replay regression suite:

```bash
pytest -v backend/tests/unit backend/tests/replay
```

Expected: **100% pass** across pricing math (`Decimal`), Thai bank slip verification (valid, underpaid exact shortfall, duplicate `trans_ref`, fake/tampered), PII Vault masking + CRM-only re-hydration, and all 12 replay scenarios.

## Part B: Interactive Split-Screen Simulator UAT (6 One-Click Presets)

| # | Preset / Scenario | Expected Left Pane (Buyer UI) | Expected Right Pane (FDE Observability Console) |
|---|---|---|---|
| 1 | **TikTok Comment "สนใจ" → LINE Handoff** | Video comment `"สนใจ"` auto-opens TikTok DM drawer; clicking **Continue on LINE OA** opens LINE tab with preserved context & unified `Customer ID` | `normalize_identity` links `tiktok_handle` + `line_user_id` to single LangGraph `thread_id`; OTel spans record cross-channel merge |
| 2 | **Compare Bundle Value vs Brand X** | Returns exact `9.43 THB/use` (`SG-SERUM-50`) vs Brand X `19.60 THB/use`, Bundle discount (`-180 THB`), Free Shipping status (`>= 990 THB`), and `[REV-*]` citations | `presale_value_math` + `presale_social_proof` tool JSON trace matches exact `Decimal` math; citation badges verified in Trace Waterfall |
| 3 | **Bank Slip Verification (4 States)** | Valid `990 THB` slip → `PAID` Receipt Flex card; Underpaid `590 THB` → exact `400.00 THB` shortfall; Duplicate → `DUPLICATE_SLIP_REF`; Fake → `INVALID_OR_FAKE` | Raw Thai address/phone/account visible in **Raw** diff column ONLY, masked in **LLM Payload**, and `crm_rehydrated = true` on `PAID` |
| 4 | **WISMO + Proactive Courier Delay** | Triggering courier delay pushes unprompted LINE Flex apology card + `SORRY100` voucher (`100 THB` off next order) | Real-time SSE `proactive_alert` + `proactive.delay_alert` OTel span logged immediately |
| 5 | **Damaged Item Refund (HITL Pause)** | Buyer submits damaged-item message + photo → empathetic acknowledgment & owner review notice; upon Owner approval, LINE receives instant replacement confirmation | LangGraph halts cleanly at `hitl_owner_approval` (`interrupt()`); Owner clicks **Approve Free Replacement** → resumes via `Command(resume=...)` |
| 6 | **Exhaust Shop THB Cap (Degraded Mode)** | Buyer still gets accurate deterministic `THB/use` pricing / WISMO answer via zero-cost template | Gateway `429` / cap trigger routes to `budget_degraded_template`; turn LLM cost = `0.00 THB`; THB Meter shows `DEGRADED` badge |
