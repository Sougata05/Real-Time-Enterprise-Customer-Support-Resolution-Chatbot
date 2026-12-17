"""Pure ASGI middlewares for request correlation, structured JSON logging, and payload limits."""

from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
logger = logging.getLogger("resolveai.api")


def get_request_id() -> str:
    """Return the active request correlation ID from contextvars."""
    return request_id_ctx.get()


def _is_valid_request_id(value: str) -> bool:
    return bool(value) and len(value) <= 128 and all(32 <= ord(ch) <= 126 for ch in value)


class PayloadTooLargeError(Exception):
    """Sentinel raised when a chunked request body exceeds max_bytes."""

    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"Request body exceeds limit of {max_bytes} bytes")
        self.max_bytes = max_bytes


class RequestContextMiddleware:
    """Pure ASGI middleware for X-Request-ID correlation and structured JSON access logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_rid = ""
        for key, value in scope.get("headers", []):
            if key.lower() == b"x-request-id":
                raw_rid = value.decode("latin-1").strip()
                break

        rid = raw_rid if _is_valid_request_id(raw_rid) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        token = request_id_ctx.set(rid)
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != b"x-request-id"
                ]
                resp_headers.append((b"x-request-id", rid.encode("latin-1")))
                message["headers"] = resp_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            client = scope.get("client")
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": rid,
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                        "client_ip": client[0] if client else None,
                    }
                )
            )
            request_id_ctx.reset(token)


class PayloadLimitMiddleware:
    """Pure ASGI middleware enforcing maximum HTTP request body size with 413 ErrorEnvelope."""

    _SKIP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _send_413(self, send: Send, rid: str) -> None:
        body = json.dumps(
            {
                "error": {
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"Request body exceeds limit of {self.max_bytes} bytes",
                    "details": {"max_bytes": self.max_bytes},
                    "request_id": rid,
                }
            }
        ).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("latin-1")),
            (b"x-request-id", rid.encode("latin-1")),
        ]
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "").upper() in self._SKIP_METHODS:
            await self.app(scope, receive, send)
            return

        rid = scope.get("state", {}).get("request_id") or get_request_id()

        for key, value in scope.get("headers", []):
            if key.lower() == b"content-length":
                try:
                    content_length = int(value.decode("latin-1").strip())
                except ValueError:
                    break
                if content_length > self.max_bytes:
                    await self._send_413(send, rid)
                    return
                break

        received_bytes = 0
        response_started = False

        async def receive_wrapper() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_bytes:
                    raise PayloadTooLargeError(self.max_bytes)
            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive_wrapper, send_wrapper)
        except PayloadTooLargeError:
            if not response_started:
                await self._send_413(send, rid)
