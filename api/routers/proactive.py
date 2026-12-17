"""Proactive outreach alert listing and anomaly scan endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query

from api.dependencies import get_db, get_event_bus, get_proactive_engine
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.proactive import (
    ProactiveAlertSchema,
    ProactiveScanRequest,
    ProactiveScanResponse,
)
from db.database import SupportDatabase
from services.event_bus import EventBus
from services.proactive_outreach import ProactiveOutreachEngine

router = APIRouter(prefix="/proactive", tags=["Proactive Outreach"])


@router.get("/alerts", response_model=PaginatedResponse[ProactiveAlertSchema])
def list_proactive_alerts(
    customer_id: str | None = Query(default=None, description="Optional customer ID filter"),
    pagination: PaginationParams = Depends(),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of proactive outreach alerts."""
    all_alerts = db.list_proactive_alerts(customer_id=customer_id)
    items = all_alerts[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_alerts),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.post("/scan", response_model=ProactiveScanResponse)
def trigger_proactive_scan(
    payload: ProactiveScanRequest = Body(default_factory=ProactiveScanRequest),
    proactive_engine: ProactiveOutreachEngine = Depends(get_proactive_engine),
    db: SupportDatabase = Depends(get_db),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Scan operational records for anomalies and emit localized proactive outreach alerts."""
    alerts = proactive_engine.scan_and_notify(customer_id=payload.customer_id)
    if alerts:
        event_bus.publish("proactive_alert", {"count": len(alerts)})
    return {
        "new_alerts": alerts,
        "total_alerts": db.list_proactive_alerts(),
    }
