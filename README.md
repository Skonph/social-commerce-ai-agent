# Omnichannel Social-Commerce Value & Trust AI Agent (`v1.1.0` — Live Thai Pilot Pack)

[![CI](https://github.com/Skonph/social-commerce-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Skonph/social-commerce-ai-agent/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Forward Deployed Engineer (FDE) Reference Architecture** for Thai solo entrepreneurs & micro-merchants selling across **TikTok / Reels** and **LINE Official Account (LINE OA)** — combining stateful **LangGraph HITL orchestration**, **zero-LLM-math `Decimal` pricing**, **EMVCo PromptPay MiniQR + CRC-16 + fail-closed multi-provider Thai bank slip verification**, **live LINE OA HMAC-SHA256 webhooks with replay dedup**, **Fernet-encrypted `SessionPiiVault` & `crm_records`**, **OpenTelemetry / Langfuse tracing**, **41 automated tests (20-scenario replay + 10 security pen-tests)**, **non-root containers (`DS-0002`) + Cosign-verified Trivy CI**, and live **Thai PDPA & THB FinOps governance via [`thai-ai-gateway:1.4.1`](https://github.com/Skonph/thai-ai-gateway/releases/tag/v1.4.1)**. Security re-audit **`SAR-SC-2026-1223-001` cleared (`SC-F-01`–`SC-F-07` closed)**.

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Next.js Split-Screen App (:3000)<br/>TikTok/LINE Simulator + Live FDE Console (SSE)"] <--> BE["FastAPI + LangGraph (:8000)<br/>SqliteSaver HITL + Decimal Tools + OTel"]
    BE --> GW["thai-ai-gateway v1.4.1 (:8001)<br/>Thai PDPA Masking + THB Caps + CCA Sec. 26"]
    BE --> DB[("SQLite WAL Store<br/>Unified IDs • Re-Hydrated CRM • Slips • Spans")]
    BE -.-> LF["Langfuse (Optional Live Export)"]
```

## Key Capabilities

1. **Unified Omnichannel Identity (TikTok → LINE OA):**
   - Commenting `"สนใจ"`, `"PRICE"`, or `"LINK"` on a mock TikTok video triggers an instant automated DM with unit-economics (`9.43 THB/use`) and a **1-Tap LINE OA Handoff** token merging both channels into a single LangGraph `customer_id` / `thread_id`.
2. **Pre-Sale "Value & Trust" Engine (Zero LLM Math):**
   - All `THB/ml`, `THB/use`, multi-tier bundle discounts, free-shipping gaps (`>= 990 THB`), and competitor comparisons (*SiamGlow 50ml* `9.43 THB/use` vs *Brand X 15ml* `19.60 THB/use`) run strictly via `decimal.Decimal` tools (`backend/app/adapters/pricing_tool.py`).
   - Grounded RAG + Verified Buyer Reviews cite explicit `[SPEC-*]` and `[REV-*]` IDs and surface honest trade-offs (e.g., disclosing `0.5% Niacinamide` in `SG-UV-40`).
3. **Fail-Closed Thai Bank Slip Verification (`SlipProviderProtocol`):**
   - Runs a **0.00 THB local EMVCo PromptPay MiniQR TLV + CRC-16 + `UNIQUE(trans_ref)` pre-filter** before calling **SlipOK** (primary) with automatic failover to **EasySlip v2** (`BedrockVisionFallbackProvider` stub for unreadable slips).
   - Live `POST /api/webhooks/line/events` image slips route straight through `verify_slip_with_providers()` with dynamic `AWAITING_PAYMENT` order resolution; unrecognized/random JPEG bytes strictly fail closed (`INVALID_OR_FAKE`, 0 paid API calls). Missing provider credentials fail closed in `live`/`production` mode.
4. **Post-Sale Reliability & True LangGraph HITL (`interrupt()`):**
   - **Proactive Courier Delay Webhook (`POST /api/webhooks/logistics/delay`):** Detects Flash/Kerry hub delays and pushes an unprompted LINE Flex apology card + `SORRY100` voucher over SSE before complaints escalate.
   - **Stateful Damaged-Item Returns:** Checks the 7-day return window deterministically (declining 15-day adversarial claims without bothering the owner), collects photo evidence, pauses LangGraph at `interrupt()`, and resumes cleanly via `Command(resume=...)` from the Right Pane Owner Console.
5. **Thai PDPA Masking, Encrypted Persistence, Webhook Security & Budget Fallback (`thai-ai-gateway v1.4.1`):**
   - Masks `THAI_NATIONAL_ID`, `THAI_MOBILE`, `THAI_BANK_ACCOUNT`, `EMAIL`, and custom `THAI_SHIPPING_ADDRESS` before external LLM calls or OTel spans; persists **Fernet-encrypted ciphertext** in both `pii_vault_entries` and `crm_records` (redacts `raw_text` & SHA-256-hashes `raw_preview` in `pdpa_diffs` in prod; full `erase_session_pii()` right-to-erasure).
   - **Security Hardening (`SAR-SC-2026-1223-001`):** Constant-time LINE `X-Line-Signature` HMAC + 24h `webhookEventId` dedup + `1 MB` body cap, `5 MB` upload cap + extension allowlist, simulator webhooks blocked (`403`) in prod & auth-guarded via `X-Console-Admin-Key`, unconditional auth + session-scoped CRM on `POST /api/sessions`, prod fail-closed on default `THAI_AI_GATEWAY_ADMIN_KEY` & missing `PII_VAULT_FERNET_KEY`, security headers (`nosniff`/`DENY`/`no-referrer`), and non-root UID `10001` Dockerfiles (`DS-0002`).
   - Enforces per-shop daily THB token caps, degrading gracefully to `0.00 THB` deterministic templates when exhausted.

---

## Quickstart

### Option A: Full Stack via Docker Compose (`thai-ai-gateway:1.4.1` + Backend + Next.js)
```bash
cp -n .env.example .env
docker compose up -d --build
```
- **Split-Screen Simulator & FDE Console:** `http://localhost:3000`
- **Backend OpenAPI / Swagger:** `http://localhost:8000/docs`
- **`thai-ai-gateway` v1.4.1 Health:** `http://localhost:8001/health`

### Option B: Run Automated Unit, Security & 20-Scenario Replay Regression Suite Locally
```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .
pytest -v tests/unit tests/replay tests/security
```

---

## AWS Bangkok (`ap-southeast-7`) Production Rollout Blueprint

Is the Local Docker Compose + SQLite MVP directly horizontally scalable? **No — intentionally scoped for zero-friction FDE demos.** To run multi-shop production workloads on AWS Thailand (`ap-southeast-7`), follow the drop-in adapter swap plan in:
- [**`docs/aws-bangkok-production-blueprint.md`**](docs/aws-bangkok-production-blueprint.md) (ECS Fargate Multi-AZ, SQS FIFO webhook buffer, Aurora PostgreSQL + `AsyncPostgresSaver` + `pgvector`, ElastiCache Valkey SSE Pub/Sub, AWS KMS, S3 Object Lock, Amazon Bedrock `ap-southeast-7`, ADOT + self-hosted Langfuse).
- [**`docs/Social-Commerce-AI-Agent-Test-Procedure.xlsx`**](docs/Social-Commerce-AI-Agent-Test-Procedure.xlsx) (**30-case `SC-01`–`SC-30`** clean `Not Run` Compliance Attestation Workbook, generated via `scripts/export_uat_attestation.py` with fork-friendly `ghcr.io/<org>/thai-ai-gateway:<tag>` placeholders).
- [**`docs/Admin-Operational-Runbook.html`**](docs/Admin-Operational-Runbook.html) (interactive `sec0`–`sec10` operator runbook: live LINE OA onboarding, SlipOK/EasySlip failover, Fernet/KMS rotation, Go-Live Gate & 72h PDPC breach SLA).
- [**`docs/uat-checklist.md`**](docs/uat-checklist.md) (7-preset UI & 20-scenario replay quick checklist).
- [**`SECURITY.md`**](SECURITY.md) • [**`ROADMAP.md`**](ROADMAP.md) • [**`SERVICES.md`**](SERVICES.md) (CVD policy, `v1.1.0` live pilot roadmap & Thai SME pilot program).

---

## License

[MIT](LICENSE)
