# Roadmap (`social-commerce-ai-agent`)

Aligned with the **A/B-Grounded Production-Hardening Plan** and staged strictly behind real Thai SME pilot pull.

---

## Horizon 1 — Live Thai Pilot Pack *(Active)*

### Sprint 1 — Trust Baseline & Gateway Upgrade (`v1.3.0`)
- [x] `SECURITY.md`, `ROADMAP.md`, `SERVICES.md`
- [x] Upgrade `thai-ai-gateway` pin from `1.1.0` → **`1.3.0`** (unlocking global `enforce` Quality Gate, grounded citations & AIP-C01 Pareto value auto-routing)

### Sprint 3 — `v1.1.0` Live Thai Pilot Pack
- [x] Upgrade gateway pin to **`thai-ai-gateway:1.5.0`** (unified preflight parity, async `httpx`, SSE lookahead streaming, Unicode anti-evasion)
- [x] **Live LINE OA Adapter (`ADAPTER_MODE=live|mock`):** `X-Line-Signature` HMAC-SHA256 verification, live Reply/Push Flex API, and Content API media download
- [x] **Provider-Agnostic Thai Bank Slip Verifier:** Local **EMVCo PromptPay MiniQR TLV + CRC-16 + `UNIQUE(trans_ref)`** pre-filter (`0.00 THB`, ~15% paid API savings) + `SlipProviderProtocol` defaulting primary to **SlipOK** with 1-env-var switch/failover to **EasySlip v2** + Bedrock Vision fallback
- [x] **Persistent Encrypted `SessionPiiVault`:** Fernet (local/pilot) / AWS KMS envelope encryption key ID config (prod) persisted in SQLite `pii_vault_entries`
- [x] Expand `pytest tests/unit tests/replay` from **`12 → 20`** scenarios

---

## Horizon 2 — Multi-Tenant AWS Bangkok SaaS (`v1.2.0`, Stage-Gated)

> Triggered by `>= 2` paid Thai SME pilot deposits.

- Execute drop-in adapter swap from [`docs/aws-bangkok-production-blueprint.md`](docs/aws-bangkok-production-blueprint.md):
  - Multi-AZ **ECS Fargate (`ap-southeast-7`)**, **Aurora PostgreSQL** + `AsyncPostgresSaver` + `pgvector`, **SQS FIFO**, **ElastiCache Valkey** SSE Pub/Sub, **S3 SSE-KMS** (`30d` PDPA slip expiry), and **S3 Object Lock WORM** (`90d–730d`)
  - Live **Flash Express / Kerry / J&T** courier tracking webhooks + official Meta/TikTok webhook signature verification
