# AWS Bangkok (`ap-southeast-7`) Production Rollout & Scalability Blueprint

> **Purpose:** Honest engineering assessment of the Local MVP's single-node limits and the drop-in **AWS Asia Pacific (Bangkok) `ap-southeast-7`** production architecture — keeping 100% of our LangGraph workflow, deterministic pricing/slip tools, and `thai-ai-gateway` v1.5.0 policies intact without business-logic rewrites.

---

## 1. Honest Scalability Verdict on the MVP Architecture

| Layer | Local / Portfolio MVP Choice | Bottleneck Under Real Thailand Social-Commerce Traffic | Production Requirement on AWS (`ap-southeast-7`) |
|---|---|---|---|
| **Compute** | Single Docker Compose stack (`frontend`, `backend`, `thai-ai-gateway`) on one host | No Multi-AZ HA; single process crash drops SSE connections & webhook ingestion | **Amazon ECS Fargate** (Multi-AZ across `ap-southeast-7a/b`) behind ALB + CloudFront + AWS WAF |
| **Database & Checkpointer** | `SQLite` (`WAL`) + `langgraph-checkpoint-sqlite` (`SqliteSaver`) | Single-writer lock contention under concurrent TikTok/LINE viral bursts; tied to local EBS/volume | **Amazon Aurora PostgreSQL** (Multi-AZ in `ap-southeast-7`) + `langgraph-checkpoint-postgres` (`AsyncPostgresSaver`) + `pgvector` (or Amazon OpenSearch Service) |
| **Webhook Ingestion** | Synchronous HTTP POST → LangGraph execution | Viral TikTok video (`1,000+` `"สนใจ"` comments/min) would time out webhook SLAs & race per-customer sessions | **Amazon SQS FIFO** keyed by `MessageGroupId = customer_id` — preserves per-buyer turn order while absorbing spikes |
| **SSE Fan-Out** | In-memory `asyncio.Queue` (`SessionSSEBus`) | Only works for a single backend container; multiple ECS tasks won't share subscribers | **Amazon ElastiCache for Valkey / Redis** Pub/Sub bridging multi-task SSE / WebSocket Push |
| **PII Vault & Secrets** | In-process Python `PiiVault` + env vars | Volatile memory lost on container restart; no HSM-backed key rotation | **AWS KMS CMK (`ap-southeast-7`)** envelope-encrypted Aurora columns + **AWS Secrets Manager** (LINE/TikTok HMAC secrets & gateway keys) |
| **Media & Audit Storage** | Ephemeral upload handling & local SQLite audit log | Unbounded disk growth; not immutable for Thailand Computer Crime Act B.E. 2560 Sec. 26 | **Amazon S3 (`ap-southeast-7`)** SSE-KMS + 30-day PDPA expiry for bank slips/damage photos; separate **S3 Object Lock (WORM)** bucket (`90d–730d`) for CCA Sec. 26 traffic logs |
| **External Integrations** | Deterministic mock adapters (TikTok, LINE, Slip, Flash/Kerry) | Simulated webhooks & offline fixtures | Official **TikTok Business API**, **LINE Messaging API** (HMAC-SHA256 `X-Line-Signature`), **SlipOK/EasySlip** or **Amazon Textract/Bedrock Vision**, **Flash/Kerry Webhook APIs** |
| **LLM Residency & FinOps** | Zero-key offline synthesizer / optional OpenAI | Need strict Thailand data residency for Tier-1 PDPA conversations | **`thai-ai-gateway` v1.5.0** pinned to **Amazon Bedrock (`ap-southeast-7`)** + per-merchant OU THB quotas & automatic `$0.00` extractive fallback |
| **Observability** | In-process OTel SDK → SQLite + SSE Waterfall | Local span retention; needs fleet-wide alerting & SLO dashboards | **AWS Distro for OpenTelemetry (ADOT)** → CloudWatch / X-Ray / Managed Prometheus + **Self-Hosted Langfuse (`ap-southeast-7`)** or PII-scrubbed Langfuse Cloud |

> **Key FDE Takeaway:** The **LangGraph StateGraph**, **deterministic `Decimal` tools**, **PII tokenization contract**, and **12-scenario replay regression suite** require **zero business-logic rewrite** — only storage/queue adapters swap cleanly at dependency injection boundaries.

---

## 2. Target Multi-AZ Production Architecture (`ap-southeast-7`)

```mermaid
flowchart TB
    BUYER["Thai Buyers<br/>TikTok Video/DM • LINE OA Mobile"] --> EDGE["Amazon CloudFront + AWS WAF<br/>HMAC Signature & Burst Rate Limit"]
    OWNER["Merchant Admin Console<br/>Next.js SSR / ECS or Amplify"] --> EDGE

    EDGE --> ALB["Application Load Balancer<br/>(Multi-AZ Public Subnets)"]

    subgraph VPC["AWS Bangkok Region (ap-southeast-7) — Private Subnets"]
        subgraph ING["Webhook Ingress & Queuing"]
            INGAPI["FastAPI Webhook Ingress (ECS Fargate)<br/>200 OK Fast Ack (<50ms)"]
            SQS["Amazon SQS FIFO<br/>MessageGroupId = customer_id<br/>+ DLQ Replay Queue"]
        end

        subgraph ORCH["Stateful LangGraph Workers (ECS Fargate Auto-Scaling)"]
            WORKER["LangGraph Consumer Tasks<br/>AsyncPostgresSaver + HITL Interrupts"]
            REDIS["Amazon ElastiCache (Valkey/Redis)<br/>Multi-Replica SSE Pub/Sub + Cache"]
        end

        subgraph GOV["Governance & AI Gateway Tier"]
            GW["thai-ai-gateway v1.5.0 (ECS HPA)<br/>PDPA Masking • Per-Shop THB Quotas<br/>Ensembling & Circuit Breakers"]
            BEDROCK["Amazon Bedrock (ap-southeast-7)<br/>Tier-1 Thai Data Residency"]
        end

        subgraph DATA["Encrypted Persistence & Immutable Audit"]
            AURORA[("Amazon Aurora PostgreSQL (Multi-AZ)<br/>Checkpoints • Orders • Encrypted CRM (KMS)<br/>pgvector SKU/Review RAG")]
            S3SLIP["Amazon S3 (ap-southeast-7)<br/>Bank Slips & Damage Photos (KMS, 30d TTL)"]
            S3WORM["Amazon S3 Object Lock (WORM)<br/>CCA B.E. 2560 Sec. 26 Logs (90d-730d)"]
            KMS["AWS KMS CMK + Secrets Manager"]
        end

        subgraph OBS["Observability Pipeline"]
            ADOT["ADOT OTel Collector"]
            LF["Self-Hosted Langfuse (ECS + RDS/ClickHouse)<br/>or PII-Scrubbed Langfuse Cloud"]
            CW["CloudWatch Alarms + X-Ray"]
        end
    end

    ALB --> INGAPI --> SQS --> WORKER
    ALB --> WORKER
    WORKER <--> REDIS
    WORKER <--> AURORA
    WORKER --> S3SLIP
    WORKER --> GW --> BEDROCK
    GW --> S3WORM
    KMS -.-> AURORA
    KMS -.-> S3SLIP
    WORKER --> ADOT --> LF
    ADOT --> CW
```

---

## 3. MVP-to-Production Component Swap Matrix

| MVP Module (`/Users/skonp/MyProjects/social-commerce-ai-agent`) | Production AWS Adapter Replacement | Code Impact on LangGraph Core |
|---|---|---|
| `backend/app/storage/sqlite_db.py` | Async `psycopg` / SQLAlchemy 2.0 repository over **Aurora PostgreSQL** | Zero (`StorageProtocol` methods unchanged) |
| `SqliteSaver` (`workflow.py`) | `langgraph.checkpoint.postgres.aio.AsyncPostgresSaver` | 3-line checkpointer swap at graph compile time |
| `SessionSSEBus` (`sse_bus.py`) | `redis.asyncio` Pub/Sub channel per `session_id` backed by **ElastiCache Valkey** | Zero (preserves `publish` / `subscribe` API) |
| `PiiVault` (`pii_vault.py`) | Aurora encrypted column + **AWS KMS** Data Key (`GenerateDataKey` / `Decrypt`) | Zero (`mask_and_store` / `rehydrate_for_crm` interface unchanged) |
| `catalog_db.py` | **Aurora `pgvector`** or **Amazon OpenSearch Service** filtered by `shop_id` & SKU ACL | Zero (`search_catalog_rag` contract unchanged) |
| `slip_verifier.py` | **SlipOK / EasySlip API** + **Amazon Textract / Bedrock Vision** QR+OCR verification + Aurora `UNIQUE(trans_ref)` | Zero (returns identical `SlipVerificationResult`) |
| `logistics_adapter.py` | Signed **Flash Express / Kerry Express** webhook handlers + EventBridge scheduler | Zero |
| `ObservabilityManager` (`telemetry.py`) | OTLP gRPC exporter → **ADOT Collector** → CloudWatch / X-Ray + Langfuse | Config-only env var change |

---

## 4. Phased AWS Rollout Roadmap & Estimated Monthly Economics

```mermaid
flowchart LR
    P0["Phase 0: Local FDE MVP<br/>Docker Compose + SQLite<br/>12 Replay Tests + 6 Presets<br/>Cost: $0 (Local)"] --> P1["Phase 1: Bangkok Pilot (1-10 Shops)<br/>2x ECS Fargate + RDS Single-AZ + SQS FIFO<br/>thai-ai-gateway v1.5.0 + Bedrock<br/>Est. ~$145-210 / mo"]
    P1 --> P2["Phase 2: Multi-Tenant SaaS (100-1,000+ Shops)<br/>Multi-AZ Aurora + ElastiCache + CloudFront/WAF<br/>S3 Object Lock + Self-Hosted Langfuse<br/>Target < 0.35 THB / Buyer Thread"]
```

### Target Unit Economics (Per Micro-Merchant)
- **Conversation Cost Target:** `< 0.35 THB` (`~$0.01 USD`) per full multi-turn buyer journey (achieved via `thai-ai-gateway` v1.5.0 ACL semantic cache hits on repetitive FAQs + zero-token deterministic pricing/slip/WISMO execution).
- **Per-Shop FinOps Isolation:** Each onboarded merchant gets an isolated `thai-ai-gateway` OU (`shop_<tenant_id>`) and daily THB cap (`POST /v1/admin/ous`). When exhausted, only that merchant gracefully degrades to `$0.00` deterministic templates without noisy-neighbor impact.

---

## 5. Production Security, PDPA & Compliance Checklist (`ap-southeast-7`)

1. **Webhook Authenticity & Replay Prevention:** Verify TikTok `X-Tt-Signature` and LINE `X-Line-Signature` HMAC-SHA256 headers at Ingress/WAF; deduplicate `webhook_event_id` in Redis with 24h TTL.
2. **Thailand PDPA Data Residency & Purpose Limitation:** Keep Aurora PostgreSQL, KMS keys, S3 slip buckets, and Bedrock calls inside `ap-southeast-7`; expire raw uploaded transfer slips after `30 days` post-reconciliation; never log unmasked `THAI_MOBILE`, `THAI_NATIONAL_ID`, `THAI_BANK_ACCOUNT`, or `THAI_SHIPPING_ADDRESS` to CloudWatch or Langfuse.
3. **Computer Crime Act B.E. 2560 Sec. 26:** Pipe `thai-ai-gateway` v1.5.0 SHA-256 hash-chained records to an S3 Object Lock Compliance bucket (`90–730 days`).
4. **Zero-Regression CI/CD Gate:** Require all **12+ LangGraph replay regression tests** and **`thai-ai-gateway` v1.5.0 eval gates** to pass on every PR before ECS blue/green Canary deployment.
