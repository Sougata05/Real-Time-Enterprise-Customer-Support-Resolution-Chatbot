"""Lightweight thread-safe in-memory EventBus for real-time Server-Sent Events (SSE)."""

from __future__ import annotations

import json
import queue
import threading
from typing import Any, Iterator


class EventBus:
    """Publishes real-time platform events to connected SSE clients."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[tuple[str, dict[str, Any]]]] = set()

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
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait((event_type, payload))
            except queue.Full:
                # Drop oldest item for stalled client rather than blocking publishers.
                try:
                    q.get_nowait()
                    q.put_nowait((event_type, payload))
                except queue.Empty:
                    pass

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
