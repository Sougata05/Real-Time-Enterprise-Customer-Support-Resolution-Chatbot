"""Lightweight thread-safe in-memory EventBus for real-time Server-Sent Events (SSE)."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any


class EventBus:
    """Publishes real-time platform events to connected SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[tuple[str, dict[str, Any]]]] = set()
        self._async_subscribers: set[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, dict[str, Any]]]]
        ] = set()

    @staticmethod
    def _enqueue_async(
        q: asyncio.Queue[tuple[str, dict[str, Any]]],
        item: tuple[str, dict[str, Any]],
    ) -> None:
        try:
            q.put_nowait(item)
        except asyncio.QueueFull:
            # Drop oldest item for stalled client on its own event loop thread.
            try:
                q.get_nowait()
                q.put_nowait(item)
            except asyncio.QueueEmpty:
                pass

    def subscribe(self) -> queue.Queue[tuple[str, dict[str, Any]]]:
        q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def publish(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._lock:
            sync_subs = list(self._subscribers)
            async_subs = list(self._async_subscribers)

        for q in sync_subs:
            try:
                q.put_nowait((event_type, payload))
            except queue.Full:
                # Drop oldest item for stalled client rather than blocking publishers.
                try:
                    q.get_nowait()
                    q.put_nowait((event_type, payload))
                except queue.Empty:
                    pass

        stale: list[
            tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, dict[str, Any]]]]
        ] = []
        for loop, aq in async_subs:
            if loop.is_closed():
                stale.append((loop, aq))
                continue
            try:
                loop.call_soon_threadsafe(self._enqueue_async, aq, (event_type, payload))
            except RuntimeError:
                stale.append((loop, aq))

        if stale:
            with self._lock:
                for sub in stale:
                    self._async_subscribers.discard(sub)

    def stream(
        self,
        heartbeat_seconds: float = 15.0,
        customer_id: str | None = None,
    ) -> Iterator[str]:
        q = self.subscribe()
        try:
            yield "event: connected\ndata: {\"status\": \"live\"}\n\n"
            while True:
                try:
                    event_type, payload = q.get(timeout=heartbeat_seconds)
                    if customer_id is not None and (
                        not isinstance(payload, dict)
                        or payload.get("customer_id") != customer_id
                    ):
                        continue
                    yield f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
        finally:
            self.unsubscribe(q)

    async def stream_async(
        self,
        heartbeat_seconds: float = 15.0,
        customer_id: str | None = None,
        is_disconnected: Callable[[], Awaitable[bool]] | None = None,
    ) -> AsyncIterator[str]:
        """Yield formatted SSE frames asynchronously with non-blocking disconnect cleanup."""
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=100)
        sub = (loop, q)
        with self._lock:
            self._async_subscribers.add(sub)
        try:
            yield "event: connected\ndata: {\"status\": \"live\"}\n\n"
            while True:
                if is_disconnected is not None and await is_disconnected():
                    break
                try:
                    event_type, payload = await asyncio.wait_for(
                        q.get(), timeout=heartbeat_seconds
                    )
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if customer_id is not None and (
                    not isinstance(payload, dict)
                    or payload.get("customer_id") != customer_id
                ):
                    continue
                yield f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            return
        finally:
            with self._lock:
                self._async_subscribers.discard(sub)
