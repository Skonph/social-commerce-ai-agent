"""Async per-session Server-Sent Events (SSE) broadcaster."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any, AsyncIterator, Dict, Set


class SessionSSEBus:
    def __init__(self) -> None:
        self._subscribers: Dict[str, Set[asyncio.Queue[str]]] = defaultdict(set)

    async def publish(self, session_id: str, event_type: str, data: Dict[str, Any]) -> None:
        queues = list(self._subscribers.get(session_id, ()))
        if not queues:
            return
        payload = json.dumps({"event": event_type, "session_id": session_id, "data": data}, ensure_ascii=False)
        for q in queues:
            await q.put(payload)

    def publish_threadsafe(self, loop: asyncio.AbstractEventLoop | None, session_id: str, event_type: str, data: Dict[str, Any]) -> None:
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.publish(session_id, event_type, data), loop)

    async def stream(self, session_id: str) -> AsyncIterator[str]:
        q: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers[session_id].add(q)
        try:
            yield f"event: connected\ndata: {json.dumps({'session_id': session_id})}\n\n"
            while True:
                try:
                    raw = await asyncio.wait_for(q.get(), timeout=15.0)
                    parsed = json.loads(raw)
                    yield f"event: {parsed['event']}\ndata: {raw}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self._subscribers[session_id].discard(q)
