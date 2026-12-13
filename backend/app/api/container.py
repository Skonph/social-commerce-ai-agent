"""Shared runtime dependency container for FastAPI + LangGraph."""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings, get_settings
from ..governance.gateway_client import ThaiAiGatewayClient
from ..governance.pii_vault import SessionPiiVault
from ..graph.nodes import AgentNodes
from ..graph.workflow import build_commerce_workflow
from ..observability.sse_bus import SessionSSEBus
from ..observability.telemetry import ObservabilityManager
from ..storage.sqlite_db import CommerceSQLiteStore


@dataclass
class AppRuntime:
    settings: Settings
    store: CommerceSQLiteStore
    pii_vault: SessionPiiVault
    gateway: ThaiAiGatewayClient
    sse_bus: SessionSSEBus
    obs: ObservabilityManager
    nodes: AgentNodes
    graph: object


def create_runtime(settings: Settings | None = None) -> AppRuntime:
    cfg = settings or get_settings()
    cfg.ensure_data_dirs()
    store = CommerceSQLiteStore(
        db_path=cfg.db_path,
        shop_id=cfg.shop_id,
        shop_name=cfg.shop_name,
        daily_cap_thb=cfg.shop_daily_budget_thb,
    )
    pii_vault = SessionPiiVault()
    sse_bus = SessionSSEBus()
    gateway = ThaiAiGatewayClient(settings=cfg, store=store, pii_vault=pii_vault)
    obs = ObservabilityManager(settings=cfg, store=store, sse_bus=sse_bus, pii_vault=pii_vault)
    nodes = AgentNodes(settings=cfg, store=store, pii_vault=pii_vault, gateway=gateway, obs=obs, sse_bus=sse_bus)
    graph = build_commerce_workflow(nodes=nodes, checkpoint_db_path=cfg.checkpoint_db_path)
    return AppRuntime(
        settings=cfg,
        store=store,
        pii_vault=pii_vault,
        gateway=gateway,
        sse_bus=sse_bus,
        obs=obs,
        nodes=nodes,
        graph=graph,
    )
