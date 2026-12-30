# AGENTS.md — `social-commerce-ai-agent`

Lean guide for human and AI contributors (`<= 90` lines; rules live in tests/CI).

## Architecture Map
- `backend/app/api/` — FastAPI routes, LINE OA webhook HMAC & dedup, simulator endpoints.
- `backend/app/governance/` — `gateway_client.py` (`thai-ai-gateway` PDPA/CCA client), `pii_vault.py` (Fernet-encrypted PII vault).
- `backend/app/graph/` — LangGraph HITL return/order state machine (`SqliteSaver` + `interrupt()`).
- `backend/app/schemas/` — Strict Pydantic request/response contracts.
- `backend/app/adapters/` & `storage/` — Deterministic `Decimal` pricing, slip verification, SQLite persistence.
- `frontend/` — Next.js 15 / React 19 / TypeScript UI (`npx tsc --noEmit` + `npm run build`).
- `backend/tests/` — `unit/`, `replay/` (20 scenarios), and `security/` pen-tests.

## Hard Invariants (Enforced by CI & Tests)
1. **Zero-LLM-Math Pricing:** All prices, bundles, discounts, and totals use `Decimal` (never `float`).
2. **PDPA & Fail-Closed Webhooks:** Route LLM traffic through `thai-ai-gateway`; keep `SessionPiiVault` encrypted and `X-Line-Signature` HMAC enforced in production.
3. **Clean tree & bounded retries:** Start agent work on a clean branch/worktree; cap automated retry loops.
4. **Static typing across both stacks:** Backend `mypy` + frontend `npx tsc --noEmit` must pass.
5. **No secrets or `backend/data/` in Git:** Never commit `.env`, API keys, or local SQLite state.

## 2-Stage PR Workflow
See [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) — **PR 1:** Contract (`schemas/`, TS types, failing tests, human-reviewed). **PR 2:** Implementation (gate-reviewed).

## Local Verification Commands
```bash
cd backend && pytest -v tests/unit tests/replay tests/security
cd frontend && npx tsc --noEmit && npm run build
mypy --follow-imports=silent --ignore-missing-imports backend/app/config.py
```
