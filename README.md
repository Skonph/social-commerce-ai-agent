# Omnichannel Social-Commerce Value & Trust AI Agent (MVP)

[![CI](https://github.com/Skonph/social-commerce-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Skonph/social-commerce-ai-agent/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Forward Deployed Engineer (FDE) Reference Architecture** for Thai solo entrepreneurs & micro-merchants selling across **TikTok / Reels** and **LINE Official Account (LINE OA)** — combining stateful **LangGraph HITL orchestration**, **zero-LLM-math `Decimal` pricing**, **EMVCo PromptPay MiniQR + CRC-16 + multi-provider Thai bank slip verification**, **live LINE OA HMAC-SHA256 webhooks**, **encrypted `SessionPiiVault`**, **OpenTelemetry / Langfuse tracing**, **20-scenario replay regression tests**, and live **Thai PDPA & THB FinOps governance via [`thai-ai-gateway:1.4.1`](https://github.com/Skonph/thai-ai-gateway/releases/tag/v1.4.1)**.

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
3. **Multimodal Thai Bank Slip Verification:**
   - Detects valid (`PAID`), underpaid (`UNDERPAID` with exact `Decimal` shortfall), duplicate transaction reference replay (`DUPLICATE_SLIP_REF`), and tampered/wrong-receiver slips (`INVALID_OR_FAKE`).
4. **Post-Sale Reliability & True LangGraph HITL (`interrupt()`):**
   - **Proactive Courier Delay Webhook (`POST /api/webhooks/logistics/delay`):** Detects Flash/Kerry hub delays and pushes an unprompted LINE Flex apology card + `SORRY100` voucher over SSE before complaints escalate.
   - **Stateful Damaged-Item Returns:** Checks the 7-day return window deterministically (declining 15-day adversarial claims without bothering the owner), collects photo evidence, pauses LangGraph at `interrupt()`, and resumes cleanly via `Command(resume=...)` from the Right Pane Owner Console.
5. **Thai PDPA Masking, Encrypted `SessionPiiVault`, CRM Re-Hydration & Budget Fallback (`thai-ai-gateway v1.4.1`):**
   - Masks `THAI_NATIONAL_ID`, `THAI_MOBILE`, `THAI_BANK_ACCOUNT`, `EMAIL`, and custom `THAI_SHIPPING_ADDRESS` before external LLM calls or OTel spans; re-hydrates shipping info strictly inside local/encrypted CRM persistence on confirmed payment.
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
- [**`docs/uat-checklist.md`**](docs/uat-checklist.md) (6-preset UI & 12-case replay scorecard).
- [**`SECURITY.md`**](SECURITY.md) • [**`ROADMAP.md`**](ROADMAP.md) • [**`SERVICES.md`**](SERVICES.md) (CVD policy, `v1.1.0` live pilot roadmap & Thai SME pilot program).

---

## License

[MIT](LICENSE)
