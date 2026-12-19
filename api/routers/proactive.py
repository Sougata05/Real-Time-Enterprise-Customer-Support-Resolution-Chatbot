"""Proactive outreach alert listing and anomaly scan endpoints under /api/v1."""

from __future__ import annotations

from collections import Counter
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, Security

from api.dependencies import (
    get_db,
    get_event_bus,
    get_proactive_engine,
    get_webhook_service,
)
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.proactive import (
    ProactiveAlertSchema,
    ProactiveScanRequest,
    ProactiveScanResponse,
)
from api.security import Principal, assert_customer_access, require_scope
from db.database import SupportDatabase
from services.event_bus import EventBus
from services.proactive_outreach import ProactiveOutreachEngine
from services.webhook_service import WebhookService

router = APIRouter(prefix="/proactive", tags=["Proactive Outreach"])


@router.get("/alerts", response_model=PaginatedResponse[ProactiveAlertSchema])
def list_proactive_alerts(
    customer_id: str | None = Query(default=None, description="Optional customer ID filter"),
    pagination: PaginationParams = Depends(),
    principal: Principal = Security(require_scope("proactive:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of proactive outreach alerts."""
    effective_customer_id = customer_id
    if principal.role == "customer":
        if customer_id is not None:
            assert_customer_access(principal, customer_id)
        effective_customer_id = principal.customer_id
    all_alerts = db.list_proactive_alerts(customer_id=effective_customer_id)
    items = all_alerts[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_alerts),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.post("/scan", response_model=ProactiveScanResponse)
def trigger_proactive_scan(
    background_tasks: BackgroundTasks,
    payload: ProactiveScanRequest = Body(default_factory=ProactiveScanRequest),
    _principal: Principal = Security(require_scope("proactive:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    proactive_engine: ProactiveOutreachEngine = Depends(get_proactive_engine),
    db: SupportDatabase = Depends(get_db),
    event_bus: EventBus = Depends(get_event_bus),
    webhook_service: WebhookService = Depends(get_webhook_service),
) -> dict[str, Any]:
    """Scan operational records for anomalies and emit localized proactive outreach alerts."""
    alerts = proactive_engine.scan_and_notify(customer_id=payload.customer_id)
    if alerts:
        counts_by_customer = Counter(alert["customer_id"] for alert in alerts)
        for cid, count in counts_by_customer.items():
            event_bus.publish("proactive_alert", {"customer_id": cid, "count": count})
        for alert in alerts:
            background_tasks.add_task(
                webhook_service.dispatch_event,
                "proactive.alert_created",
                dict(alert),
            )
    return {
        "new_alerts": alerts,
        "total_alerts": db.list_proactive_alerts(),
    }
