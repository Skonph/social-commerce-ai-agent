# Architecture & State Design

For the end-to-end **AWS Bangkok (`ap-southeast-7`) Multi-AZ Production Scalability Blueprint** (ECS Fargate, SQS FIFO, Aurora PostgreSQL + `AsyncPostgresSaver`, ElastiCache Valkey SSE Pub/Sub, KMS, S3 Object Lock, and self-hosted Langfuse), see [`docs/aws-bangkok-production-blueprint.md`](./aws-bangkok-production-blueprint.md).

## 1. Local MVP Components
1. **Next.js Split-Screen Console (`frontend/`):** Interactive TikTok Video/DM + LINE OA Mobile simulator paired with live SSE LangGraph graph visualization, PDPA diffing, THB budget controls, and an OpenTelemetry/Langfuse span waterfall.
2. **FastAPI + LangGraph Orchestrator (`backend/`):** Runs stateful `CustomerSessionState` over `SqliteSaver` checkpoints, supporting deterministic `Decimal` tools, real `interrupt()` / `Command(resume=...)` owner HITL pauses, and OTel span emission.
3. **LLM Security & FinOps Gateway (`ghcr.io/skonph/thai-ai-gateway:1.5.0`):** Handles Thai PDPA masking (`THAI_NATIONAL_ID`, `THAI_MOBILE`, `THAI_BANK_ACCOUNT`, `CREDIT_CARD`, custom `THAI_SHIPPING_ADDRESS`), per-shop daily THB quota enforcement (`429`), and CCA Sec. 26 SHA-256 hash-chained audit logs.

## 2. Strict Engineering Invariants
- **Zero LLM Arithmetic:** Prices, `THB/ml`, `THB/use`, bundle tiers, free-shipping gaps (`>= 990.00 THB`), and bank slip shortfalls use Python `decimal.Decimal` exclusively.
- **Zero Raw PII Egress:** Sensitive customer fields are captured in `SessionPiiVault`, redacted before external LLM calls & OTel/Langfuse span attributes, and re-hydrated strictly during confirmed SQLite CRM persistence.
