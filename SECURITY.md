# Security Policy

## Supported Versions

Active security patches, guardrail updates, and regression tests target the `main` branch.

| Version / Branch | Supported |
| --- | --- |
| `main` | Yes |
| Earlier snapshots | No — upgrade to latest `main` |

## Reporting a Vulnerability

**Please do not open a public GitHub Issue for an unpatched security vulnerability.** Report privately via:

1. **GitHub Private Security Advisory (Recommended):** [`https://github.com/Skonph/social-commerce-ai-agent/security/advisories/new`](https://github.com/Skonph/social-commerce-ai-agent/security/advisories/new)
2. **Email:** `skonph@gmail.com`

**Response Target:** We aim to acknowledge responsible reports within **48 hours** and target a critical patch within **7 days** before coordinated disclosure.

## Scope & Safe-Harbor Transparency

This repository operates a **community Coordinated Vulnerability Disclosure (CVD)** program.
- There is **no formal third-party external penetration test or cash bug bounty program yet**; reports are triaged directly by the maintainers under the MIT License.
- Good-faith testing against your own local/staging deployments is welcome.
- **In scope:** Thai bank slip forgery/replay bypasses (`UNDERPAID`, `DUPLICATE_SLIP_REF`, `INVALID_OR_FAKE`), LINE OA webhook signature verification, Thai PDPA `SessionPiiVault` leakage into LLM prompts or OpenTelemetry/Langfuse spans, LangGraph HITL return-window bypasses, and `thai-ai-gateway` governance bypasses.

## Production Security Checklist

Before connecting real Thai merchant channels or customer funds:
- Set strong secrets for `THAI_AI_GATEWAY_ADMIN_KEY`, `LINE_CHANNEL_SECRET`, and slip-provider API keys via Secrets Manager / SSM.
- Enable persistent encrypted storage for `SessionPiiVault` (`PII_VAULT_FERNET_KEY` / `PII_VAULT_KMS_KEY_ID` — fails closed in `APP_ENV=production`) and never expose raw PII in logs or traces.
- Keep `thai-ai-gateway` pinned to `1.5.0+` with Quality Gate and Thai PDPA masking enabled.
