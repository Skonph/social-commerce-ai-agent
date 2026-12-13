"""OpenTelemetry TracerProvider + PII-scrubbed Live SSE Span Processor + optional Langfuse export."""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from typing import Any, Dict, Iterator, List, Optional

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider

from ..config import Settings
from ..governance.pii_vault import SessionPiiVault
from ..storage.sqlite_db import CommerceSQLiteStore
from .sse_bus import SessionSSEBus


class LiveSSESpanProcessor(SpanProcessor):
    def __init__(self, store: CommerceSQLiteStore, sse_bus: SessionSSEBus, pii_vault: SessionPiiVault):
        self.store = store
        self.sse_bus = sse_bus
        self.pii_vault = pii_vault
        self.event_loop: Optional[asyncio.AbstractEventLoop] = None

    def on_start(self, span: Any, parent_context: Any = None) -> None:  # pragma: no cover
        return

    def on_end(self, span: ReadableSpan) -> None:
        attrs = dict(span.attributes or {})
        session_id = str(attrs.get("session.id") or "")
        if not session_id:
            return

        # Scrub any accidental PII before saving to SQLite trace_spans or pushing to SSE
        safe_attrs: Dict[str, Any] = {}
        citations: List[str] = []
        for k, v in attrs.items():
            if k == "rag.citations" and isinstance(v, (tuple, list, str)):
                if isinstance(v, str):
                    citations = [c for c in v.split(",") if c]
                else:
                    citations = [str(c) for c in v]
            if isinstance(v, str):
                safe_attrs[k] = self.pii_vault.scrub_for_telemetry(v, session_id)
            else:
                safe_attrs[k] = v

        start_ns = span.start_time or 0
        end_ns = span.end_time or start_ns
        duration_ms = round((end_ns - start_ns) / 1_000_000.0, 2)
        ctx = span.get_span_context()
        parent_ctx = span.parent
        record = {
            "span_id": f"{ctx.span_id:016x}",
            "trace_id": f"{ctx.trace_id:032x}",
            "parent_span_id": f"{parent_ctx.span_id:016x}" if parent_ctx else None,
            "name": span.name,
            "status": "ERROR" if span.status.status_code.name == "ERROR" else "OK",
            "start_ms": round(start_ns / 1_000_000.0, 2),
            "duration_ms": duration_ms,
            "attributes": safe_attrs,
            "citations": citations,
        }
        self.store.record_trace_span(session_id, record)
        self.sse_bus.publish_threadsafe(self.event_loop, session_id, "otel_span", record)

    def shutdown(self) -> None:
        return

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


class ObservabilityManager:
    def __init__(self, settings: Settings, store: CommerceSQLiteStore, sse_bus: SessionSSEBus, pii_vault: SessionPiiVault):
        self.settings = settings
        self.store = store
        self.sse_bus = sse_bus
        self.pii_vault = pii_vault
        self.provider = TracerProvider()
        self.sse_processor = LiveSSESpanProcessor(store=store, sse_bus=sse_bus, pii_vault=pii_vault)
        self.provider.add_span_processor(self.sse_processor)
        trace.set_tracer_provider(self.provider)
        self.tracer = self.provider.get_tracer("social-commerce-ai-agent", settings.app_version)

        self.langfuse_enabled = bool(settings.langfuse_public_key and settings.langfuse_secret_key)
        self._langfuse_client: Any = None
        if self.langfuse_enabled:
            try:
                from langfuse import Langfuse  # type: ignore

                self._langfuse_client = Langfuse(
                    public_key=settings.langfuse_public_key,
                    secret_key=settings.langfuse_secret_key,
                    host=settings.langfuse_host,
                )
            except Exception:
                self.langfuse_enabled = False

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.sse_processor.event_loop = loop

    @contextlib.contextmanager
    def start_span(
        self,
        name: str,
        session_id: str,
        attributes: Optional[Dict[str, Any]] = None,
        citations: Optional[List[str]] = None,
    ) -> Iterator[Any]:
        with self.tracer.start_as_current_span(name) as span:
            span.set_attribute("session.id", session_id)
            if citations:
                span.set_attribute("rag.citations", ",".join(citations))
            if attributes:
                for k, v in attributes.items():
                    if isinstance(v, str):
                        span.set_attribute(k, self.pii_vault.scrub_for_telemetry(v, session_id))
                    elif isinstance(v, (int, float, bool)):
                        span.set_attribute(k, v)
            yield span

    def emit_turn_to_langfuse(self, session_id: str, turn_id: str, intent: str, cost_thb: float, citations: List[str]) -> None:
        if not self.langfuse_enabled or not self._langfuse_client:
            return
        try:  # pragma: no cover
            trace_obj = self._langfuse_client.trace(
                id=f"{session_id}-{turn_id}-{uuid.uuid4().hex[:6]}",
                name="omnichannel_agent_turn",
                session_id=session_id,
                tags=[intent, f"shop:{self.settings.shop_id}"],
                metadata={"cost_thb": cost_thb, "citations": citations, "ts": time.time()},
            )
            trace_obj.score(name="citation_grounded", value=1.0 if citations else 0.5)
        except Exception:
            pass
