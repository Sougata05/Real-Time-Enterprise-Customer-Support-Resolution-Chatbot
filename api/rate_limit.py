"""Per-app sliding-window rate limiter and FastAPI rate-limit dependencies."""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request, Security

from api.errors import RateLimitExceededError
from api.security import Principal, get_current_principal


class InMemoryRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        window_seconds: int = 60,
        limits: dict[str, int] | None = None,
    ) -> None:
        self.enabled = enabled
        self.window_seconds = window_seconds
        self.limits = dict(limits or {})
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(
        self,
        bucket: str,
        subject: str,
        limit: int | None = None,
    ) -> tuple[bool, int]:
        """Check and record one request against the sliding-window budget."""
        effective_limit = (
            self.limits.get(bucket, self.limits.get("default", 0))
            if limit is None
            else limit
        )
        if not self.enabled or effective_limit <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - self.window_seconds
        key = f"{bucket}:{subject}"
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= effective_limit:
                retry_after = max(1, int(math.ceil(q[0] + self.window_seconds - now)))
                return False, retry_after
            q.append(now)
            return True, 0


def rate_limit(bucket: str = "default") -> Callable[..., None]:
    """Build a FastAPI dependency enforcing per-API-key rate limits."""

    def _dependency(
        request: Request,
        principal: Principal = Security(get_current_principal),
    ) -> None:
        limiter: InMemoryRateLimiter | None = getattr(
            request.app.state, "rate_limiter", None
        )
        if limiter is None:
            return
        allowed, retry_after = limiter.check(bucket, f"key:{principal.key_id}")
        if not allowed:
            raise RateLimitExceededError(retry_after=retry_after)

    return _dependency


def rate_limit_ip(bucket: str = "default") -> Callable[..., None]:
    """Build a FastAPI dependency enforcing per-IP rate limits on public routes."""

    def _dependency(request: Request) -> None:
        limiter: InMemoryRateLimiter | None = getattr(
            request.app.state, "rate_limiter", None
        )
        if limiter is None:
            return
        client_host = request.client.host if request.client else "unknown"
        allowed, retry_after = limiter.check(bucket, f"ip:{client_host}")
        if not allowed:
            raise RateLimitExceededError(retry_after=retry_after)

    return _dependency
