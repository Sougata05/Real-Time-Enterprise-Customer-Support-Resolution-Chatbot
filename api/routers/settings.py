"""Runtime threshold tuning and demo data reset endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request, Security

from api.dependencies import get_db, get_event_bus, get_orchestrator
from api.errors import AuthorizationError
from api.rate_limit import rate_limit
from api.schemas.settings import (
    DemoResetResponse,
    ThresholdUpdateRequest,
    ThresholdUpdateResponse,
)
from api.security import Principal, require_scope
from db.database import SupportDatabase
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus

router = APIRouter(tags=["Settings & Demo"])


@router.post("/settings/threshold", response_model=ThresholdUpdateResponse)
def update_threshold(
    payload: ThresholdUpdateRequest = Body(default_factory=ThresholdUpdateRequest),
    _principal: Principal = Security(require_scope("settings:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Clamp and update the runtime confidence escalation threshold."""
    raw = (
        payload.confidence_threshold
        if payload.confidence_threshold is not None
        else orchestrator.scorer.threshold
    )
    clamped = round(max(0.30, min(0.95, float(raw))), 2)
    orchestrator.scorer.threshold = clamped
    event_bus.publish("threshold_updated", {"confidence_threshold": clamped})
    return {"confidence_threshold": clamped}


@router.post("/demo/reset", response_model=DemoResetResponse)
def reset_demo(
    request: Request,
    _principal: Principal = Security(require_scope("demo:reset")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Reset conversations, handoffs, alerts, surveys, and feedback back to demo seed state."""
    if not getattr(request.app.state, "enable_demo_endpoints", False):
        raise AuthorizationError("Demo endpoints are disabled")
    db.reset_demo_data()
    event_bus.publish("demo_reset", {"status": "reset"})
    return {
        "status": "reset",
        "customers": db.list_customers(),
    }
