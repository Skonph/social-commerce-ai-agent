"""FastAPI Application Entrypoint for Omnichannel Social-Commerce Value & Trust AI Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.console import create_console_router
from .api.container import create_runtime
from .api.webhooks import create_webhooks_router


def create_app() -> FastAPI:
    runtime = create_runtime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        runtime.gateway.check_health_and_bootstrap()
        yield

    app = FastAPI(
        title=runtime.settings.app_name,
        version=runtime.settings.app_version,
        lifespan=lifespan,
    )
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "service": "social-commerce-ai-agent",
            "version": runtime.settings.app_version,
            "gateway_mode": runtime.settings.gateway_mode,
            "thai_ai_gateway_reachable": runtime.gateway.is_live_reachable,
            "langfuse_enabled": runtime.obs.langfuse_enabled,
        }

    app.include_router(create_webhooks_router(runtime))
    app.include_router(create_console_router(runtime))
    return app


app = create_app()
