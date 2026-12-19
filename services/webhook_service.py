"""Outbound webhook registration, SSRF validation, HMAC-SHA256 signing, and async HTTP delivery."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import time
import urllib.parse
import uuid
from typing import Any

import httpx

from db.database import SupportDatabase, utc_now

ALLOWED_WEBHOOK_EVENTS: frozenset[str] = frozenset(
    {
        "handoff.escalated",
        "handoff.resolved",
        "proactive.alert_created",
        "survey.submitted",
    }
)

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "metadata.google.internal",
    }
)


def _is_restricted_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        mapped = ip_obj.ipv4_mapped
        return (
            mapped.is_private
            or mapped.is_loopback
            or mapped.is_link_local
            or mapped.is_multicast
            or mapped.is_reserved
            or mapped.is_unspecified
        )
    return False


def validate_webhook_url(
    url: str,
    *,
    allow_private: bool = False,
    require_dns_resolution: bool = False,
) -> str:
    """Validate an outbound webhook URL against scheme, userinfo, and SSRF IP/host rules."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("Webhook URL must use http or https scheme")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must include a valid host without credentials")

    host = parsed.hostname.lower()
    if not allow_private and (
        host in _BLOCKED_HOSTNAMES
        or host.endswith(".localhost")
        or host.endswith(".local")
    ):
        raise ValueError("Webhook URL host is not permitted")

    def _check_ip(ip_str: str) -> None:
        ip_obj = ipaddress.ip_address(ip_str)
        if not allow_private and _is_restricted_ip(ip_obj):
            raise ValueError("Webhook URL resolves to a restricted IP range")

    try:
        ipaddress.ip_address(host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        _check_ip(host)
        return parsed.geturl()

    if not allow_private:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            if require_dns_resolution:
                raise ValueError(f"Webhook host resolution failed for {host}") from exc
            return parsed.geturl()
        for info in infos:
            _check_ip(info[4][0].split("%")[0])

    return parsed.geturl()


def sign_webhook_payload(secret: str, timestamp: int, raw_body: bytes) -> str:
    """Compute replay-resistant sha256=<hex> HMAC-SHA256 signature over '<timestamp>.<body>'."""
    message = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class WebhookService:
    """Manage outbound webhook subscriptions and deliver signed event payloads asynchronously."""

    def __init__(
        self,
        db: SupportDatabase,
        *,
        allow_private_urls: bool = False,
        timeout_seconds: float = 5.0,
        max_attempts: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_backoff_seconds: float = 0.05,
    ) -> None:
        self.db = db
        self._allow_private_urls = allow_private_urls
        self._timeout_seconds = float(timeout_seconds)
        self._max_attempts = max(1, int(max_attempts))
        self._transport = transport
        self._retry_backoff_seconds = float(retry_backoff_seconds)
        self._logger = logging.getLogger("resolveai.webhooks")

    def register_webhook(
        self,
        *,
        url: str,
        events: list[str],
        description: str = "",
        created_by_key_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate URL and events, generate a whsec_ signing secret, and persist the subscription."""
        validated_url = validate_webhook_url(
            url,
            allow_private=self._allow_private_urls,
            require_dns_resolution=False,
        )
        deduped_events = list(dict.fromkeys(events))
        if not deduped_events or any(ev not in ALLOWED_WEBHOOK_EVENTS for ev in deduped_events):
            raise ValueError(
                f"Webhook events must be a non-empty subset of {sorted(ALLOWED_WEBHOOK_EVENTS)}"
            )
        secret = f"whsec_{secrets.token_urlsafe(32)}"
        return self.db.create_webhook(
            url=validated_url,
            events=deduped_events,
            description=description.strip(),
            secret=secret,
            created_by_key_id=created_by_key_id,
        )

    async def dispatch_event(
        self,
        event_type: str,
        data: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Sign and deliver an event payload to all active matching webhook subscriptions."""
        subs = self.db.list_active_webhooks_for_event(event_type)
        if not subs:
            return []

        deliveries: list[dict[str, Any]] = []
        for sub in subs:
            delivery_id = f"WHD-{uuid.uuid4().hex[:8].upper()}"
            ts = int(time.time())
            envelope: dict[str, Any] = {
                "event": event_type,
                "data": data,
                "timestamp": utc_now(),
            }
            raw_body = json.dumps(
                envelope,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")

            if self._transport is None:
                try:
                    validate_webhook_url(
                        sub["url"],
                        allow_private=self._allow_private_urls,
                        require_dns_resolution=True,
                    )
                except ValueError as exc:
                    recorded = self._safe_record_delivery(
                        delivery_id=delivery_id,
                        webhook_id=sub["webhook_id"],
                        event_type=event_type,
                        payload=envelope,
                        status="failed",
                        http_status=None,
                        attempts=1,
                        error_message=str(exc),
                    )
                    if recorded is not None:
                        deliveries.append(recorded)
                    continue

            signature = sign_webhook_payload(sub["secret"], ts, raw_body)
            headers = {
                "Content-Type": "application/json",
                "X-ResolveAI-Event": event_type,
                "X-ResolveAI-Delivery-ID": delivery_id,
                "X-ResolveAI-Timestamp": str(ts),
                "X-ResolveAI-Signature": signature,
            }

            status = "failed"
            http_status: int | None = None
            error_message = ""
            attempts_used = 0

            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout_seconds,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client:
                    for attempt in range(1, self._max_attempts + 1):
                        attempts_used = attempt
                        try:
                            resp = await client.post(
                                sub["url"],
                                content=raw_body,
                                headers=headers,
                            )
                            http_status = resp.status_code
                            if 200 <= resp.status_code < 300:
                                status = "succeeded"
                                error_message = ""
                                break
                            error_message = f"HTTP {resp.status_code}"
                            if resp.status_code < 500:
                                break
                        except httpx.HTTPError as exc:
                            http_status = None
                            error_message = str(exc) or exc.__class__.__name__
                        if attempt < self._max_attempts and self._retry_backoff_seconds > 0:
                            await asyncio.sleep(self._retry_backoff_seconds * attempt)
            except Exception as exc:  # pragma: no cover - defensive guard
                status = "failed"
                error_message = str(exc) or exc.__class__.__name__
                attempts_used = max(1, attempts_used)

            recorded = self._safe_record_delivery(
                delivery_id=delivery_id,
                webhook_id=sub["webhook_id"],
                event_type=event_type,
                payload=envelope,
                status=status,
                http_status=http_status,
                attempts=max(1, attempts_used),
                error_message=error_message,
            )
            if recorded is not None:
                deliveries.append(recorded)

        return deliveries

    def _safe_record_delivery(
        self,
        *,
        delivery_id: str,
        webhook_id: str,
        event_type: str,
        payload: dict[str, Any],
        status: str,
        http_status: int | None,
        attempts: int,
        error_message: str,
    ) -> dict[str, Any] | None:
        try:
            return self.db.record_webhook_delivery(
                delivery_id=delivery_id,
                webhook_id=webhook_id,
                event_type=event_type,
                payload=payload,
                status=status,
                http_status=http_status,
                attempts=attempts,
                error_message=error_message,
            )
        except Exception as exc:
            self._logger.warning(
                "Failed to persist webhook delivery %s for %s: %s",
                delivery_id,
                webhook_id,
                exc,
            )
            return None
