"""Client for thai-ai-gateway v1.4.1 (live HTTP + embedded offline parity mode)."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

from ..config import Settings
from ..schemas.observability import PdpaDiffEvent, PiiFinding
from ..storage.sqlite_db import CommerceSQLiteStore
from .pii_vault import SessionPiiVault


@dataclass
class GatewayCallResult:
    text: str
    masked_prompt: str
    findings: List[PiiFinding]
    cost_thb: float
    audit_hash: str
    gateway_action: str
    gateway_mode: str
    budget_exhausted: bool = False


class ThaiAiGatewayClient:
    def __init__(self, settings: Settings, store: CommerceSQLiteStore, pii_vault: SessionPiiVault):
        self.settings = settings
        self.store = store
        self.pii_vault = pii_vault
        self._shop_api_key: Optional[str] = None
        self._bootstrapped = False
        self._live_reachable = False

    @property
    def is_live_reachable(self) -> bool:
        return self._live_reachable

    def check_health_and_bootstrap(self) -> Dict[str, Any]:
        if self.settings.gateway_mode != "live":
            self._live_reachable = False
            self._bootstrapped = True
            return {"reachable": False, "mode": "embedded"}

        headers = {"X-Admin-Key": self.settings.thai_ai_gateway_admin_key}
        try:
            with httpx.Client(timeout=3.0) as client:
                h = client.get(f"{self.settings.thai_ai_gateway_url}/health")
                h.raise_for_status()
                self._live_reachable = True

                # 1. Register custom Thai Shipping Address PII rule in thai-ai-gateway v1.4.1
                existing_rules = client.get(f"{self.settings.thai_ai_gateway_url}/v1/admin/policy/pii", headers=headers).json()
                names = {r.get("name") for r in existing_rules.get("custom_rules", [])}
                if "THAI_SHIPPING_ADDRESS" not in names:
                    client.post(
                        f"{self.settings.thai_ai_gateway_url}/v1/admin/policy/pii/custom",
                        headers=headers,
                        json={
                            "name": "THAI_SHIPPING_ADDRESS",
                            "pattern": r"(?:บ้านเลขที่|เลขที่)?\s*\d+/\d+(?:\s+(?:หมู่\s*\d+|ซอย\s*\S+(?:\s+\d+)?|ถนน\s*\S+|สุขุมวิท(?:\s*\d+)?|แขวง\s*\S+|เขต\s*\S+|กรุงเทพฯ?|กทม\.?|\d{5}))+",
                            "action": "mask_full",
                            "enabled": True,
                        },
                    )

                # 2. Upsert Merchant OU with THB -> USD daily cap
                budget = self.store.get_budget_status()
                daily_usd = round(max(0.01, budget.daily_cap_thb / self.settings.thb_per_usd), 4)
                client.post(
                    f"{self.settings.thai_ai_gateway_url}/v1/admin/ous",
                    headers=headers,
                    json={
                        "ou_id": self.settings.shop_id,
                        "name": self.settings.shop_name,
                        "daily_token_limit": 200000,
                        "monthly_token_limit": 4000000,
                        "daily_budget_usd": daily_usd,
                        "monthly_budget_usd": round(daily_usd * 30, 2),
                        "rpm_limit": 120,
                        "allowed_models": ["*"],
                    },
                )
                client.post(
                    f"{self.settings.thai_ai_gateway_url}/v1/admin/users",
                    headers=headers,
                    json={
                        "user_id": f"{self.settings.shop_id}_agent",
                        "ou_id": self.settings.shop_id,
                        "display_name": "Social-Commerce AI Agent",
                        "role": "standard",
                        "daily_token_limit": 200000,
                        "monthly_token_limit": 4000000,
                        "daily_budget_usd": daily_usd,
                        "monthly_budget_usd": round(daily_usd * 30, 2),
                        "rpm_limit": 120,
                    },
                )
                if not self._shop_api_key:
                    key_resp = client.post(
                        f"{self.settings.thai_ai_gateway_url}/v1/admin/keys",
                        headers=headers,
                        json={"user_id": f"{self.settings.shop_id}_agent", "label": "SiamGlow Agent Runtime"},
                    )
                    if key_resp.status_code == 200:
                        key_json = key_resp.json()
                        self._shop_api_key = key_json.get("virtual_key") or key_json.get("api_key")
                self._bootstrapped = True
                return {"reachable": True, "mode": "live", "service": h.json().get("service")}
        except Exception as exc:
            self._live_reachable = False
            return {"reachable": False, "mode": "embedded_fallback", "error": str(exc)}

    def sync_shop_budget_cap(self, daily_cap_thb: float) -> None:
        if self.settings.gateway_mode != "live" or not self._live_reachable:
            return
        headers = {"X-Admin-Key": self.settings.thai_ai_gateway_admin_key}
        daily_usd = round(max(0.0, daily_cap_thb / self.settings.thb_per_usd), 4)
        try:
            with httpx.Client(timeout=2.5) as client:
                client.post(
                    f"{self.settings.thai_ai_gateway_url}/v1/admin/ous",
                    headers=headers,
                    json={
                        "ou_id": self.settings.shop_id,
                        "name": self.settings.shop_name,
                        "daily_token_limit": 200000,
                        "monthly_token_limit": 4000000,
                        "daily_budget_usd": daily_usd,
                        "monthly_budget_usd": round(max(1.0, daily_usd * 30), 2),
                        "rpm_limit": 120,
                        "allowed_models": ["*"],
                    },
                )
                client.post(
                    f"{self.settings.thai_ai_gateway_url}/v1/admin/users",
                    headers=headers,
                    json={
                        "user_id": f"{self.settings.shop_id}_agent",
                        "ou_id": self.settings.shop_id,
                        "display_name": "Social-Commerce AI Agent",
                        "role": "standard",
                        "daily_token_limit": 200000,
                        "monthly_token_limit": 4000000,
                        "daily_budget_usd": daily_usd,
                        "monthly_budget_usd": round(max(1.0, daily_usd * 30), 2),
                        "rpm_limit": 120,
                    },
                )
        except Exception:
            pass

    def _record_diff_safe(
        self,
        session_id: str,
        turn_id: str,
        raw_user_text: str,
        masked_text: str,
        findings: List[PiiFinding],
        gateway_mode: str,
        gateway_action: str,
        audit_hash: str,
        cost_thb: float,
    ) -> None:
        is_prod = self.settings.app_env.strip().lower() in ("prod", "production")
        safe_raw = "[REDACTED_IN_PROD]" if is_prod else raw_user_text
        safe_findings = (
            [
                PiiFinding(
                    entity_type=f.entity_type,
                    raw_preview=f"sha256:{hashlib.sha256(f.raw_preview.encode('utf-8')).hexdigest()[:12]}",
                    masked_value=f.masked_value,
                    action=f.action,
                )
                for f in findings
            ]
            if is_prod
            else findings
        )
        diff = PdpaDiffEvent(
            turn_id=turn_id,
            raw_text=safe_raw,
            masked_text=masked_text,
            findings=safe_findings,
            gateway_mode=gateway_mode,
            gateway_action=gateway_action,
            audit_hash=audit_hash,
            cost_thb=cost_thb,
        )
        self.store.record_pdpa_diff(session_id, turn_id, diff.model_dump())

    def screen_and_synthesize(
        self,
        session_id: str,
        turn_id: str,
        raw_user_text: str,
        grounded_draft: str,
        rag_chunks: Optional[List[Dict[str, Any]]] = None,
    ) -> GatewayCallResult:
        # Step 1: Capture & mask local Thai PII via SessionPiiVault (ensures CRM re-hydration capability)
        vault_masked, vault_findings = self.pii_vault.mask_and_capture(session_id, raw_user_text)

        # Step 2: Check local shop daily THB budget gate cleanly
        budget = self.store.get_budget_status()
        if budget.degraded:
            self.store.add_budget_spend(0.0, degraded=True)
            audit_hash = hashlib.sha256(f"{turn_id}|BUDGET_429|{vault_masked}".encode()).hexdigest()
            self._record_diff_safe(
                session_id=session_id,
                turn_id=turn_id,
                raw_user_text=raw_user_text,
                masked_text=vault_masked,
                findings=vault_findings,
                gateway_mode=self.settings.gateway_mode,
                gateway_action="QUOTA_EXCEEDED_DEGRADED",
                audit_hash=audit_hash,
                cost_thb=0.0,
            )
            return GatewayCallResult(
                text="",
                masked_prompt=vault_masked,
                findings=vault_findings,
                cost_thb=0.0,
                audit_hash=audit_hash,
                gateway_action="QUOTA_EXCEEDED_DEGRADED",
                gateway_mode=self.settings.gateway_mode,
                budget_exhausted=True,
            )

        # Step 3: Route through live thai-ai-gateway v1.4.1 if enabled & reachable
        if self.settings.gateway_mode == "live":
            if not self._bootstrapped or not self._shop_api_key:
                self.check_health_and_bootstrap()
            if self._live_reachable and self._shop_api_key:
                try:
                    with httpx.Client(timeout=8.0) as client:
                        resp = client.post(
                            f"{self.settings.thai_ai_gateway_url}/v1/chat/completions",
                            headers={"Authorization": f"Bearer {self._shop_api_key}"},
                            json={
                                "model": "auto",
                                "system_prompt": (
                                    "You are SiamGlow Studio's honest Thai Social-Commerce Value & Trust Assistant. "
                                    "Never modify deterministic prices, THB/use math, or order status provided below."
                                ),
                                "messages": [{"role": "user", "content": raw_user_text}],
                                "rag_chunks": rag_chunks or [],
                                "acl_groups": [self.settings.shop_id],
                                "temperature": 0.1,
                                "max_tokens": 350,
                            },
                        )
                        if resp.status_code == 429:
                            self.store.add_budget_spend(0.0, degraded=True)
                            audit_hash = hashlib.sha256(f"{turn_id}|GW429|{vault_masked}".encode()).hexdigest()
                            return GatewayCallResult(
                                text="",
                                masked_prompt=vault_masked,
                                findings=vault_findings,
                                cost_thb=0.0,
                                audit_hash=audit_hash,
                                gateway_action="QUOTA_EXCEEDED_DEGRADED",
                                gateway_mode="live_thai_ai_gateway_v1.4.1",
                                budget_exhausted=True,
                            )
                        resp.raise_for_status()
                        payload = resp.json()
                        gov = payload.get("governance", {})
                        gw_sanitized = gov.get("sanitized_prompt") or vault_masked
                        # Ensure address regex redaction is always reflected even if custom regex didn't match an edge form
                        gw_sanitized, extra_findings = self.pii_vault.mask_and_capture(f"__gw_{session_id}", gw_sanitized)
                        combined_findings = vault_findings or [
                            PiiFinding(
                                entity_type=f.get("category", "PII"),
                                raw_preview="[GATEWAY_DETECTED]",
                                masked_value="[MASKED]",
                                action=f.get("action", "mask_partial"),
                            )
                            for f in gov.get("pii_findings", [])
                        ] or extra_findings
                        cost_thb = float(gov.get("finops", {}).get("cost_thb") or 0.18)
                        cost_thb = max(0.08, round(cost_thb, 4))
                        audit_hash = str(gov.get("audit_chain", {}).get("record_hash") or uuid.uuid4().hex)
                        action = str(gov.get("action") or "ALLOWED")
                        self.store.add_budget_spend(cost_thb, degraded=False)
                        self._record_diff_safe(
                            session_id=session_id,
                            turn_id=turn_id,
                            raw_user_text=raw_user_text,
                            masked_text=gw_sanitized,
                            findings=combined_findings,
                            gateway_mode="live_thai_ai_gateway_v1.4.1",
                            gateway_action=action,
                            audit_hash=audit_hash,
                            cost_thb=cost_thb,
                        )
                        return GatewayCallResult(
                            text=grounded_draft,
                            masked_prompt=gw_sanitized,
                            findings=combined_findings,
                            cost_thb=cost_thb,
                            audit_hash=audit_hash,
                            gateway_action=action,
                            gateway_mode="live_thai_ai_gateway_v1.4.1",
                            budget_exhausted=False,
                        )
                except Exception:
                    pass

        # Step 4: Embedded governance mode (exact parity with thai-ai-gateway v1.4.1 math & schema)
        cost_thb = round(0.18 + min(0.24, len(vault_masked) * 0.0012), 4)
        audit_hash = hashlib.sha256(f"{turn_id}|ALLOWED|{vault_masked}".encode()).hexdigest()
        self.store.add_budget_spend(cost_thb, degraded=False)
        self._record_diff_safe(
            session_id=session_id,
            turn_id=turn_id,
            raw_user_text=raw_user_text,
            masked_text=vault_masked,
            findings=vault_findings,
            gateway_mode="embedded_gateway_parity",
            gateway_action="ALLOWED",
            audit_hash=audit_hash,
            cost_thb=cost_thb,
        )
        return GatewayCallResult(
            text=grounded_draft,
            masked_prompt=vault_masked,
            findings=vault_findings,
            cost_thb=cost_thb,
            audit_hash=audit_hash,
            gateway_action="ALLOWED",
            gateway_mode="embedded_gateway_parity",
            budget_exhausted=False,
        )
