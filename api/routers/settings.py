"""Runtime threshold tuning and demo data reset endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request, Security

from api.dependencies import get_db, get_event_bus, get_orchestrator
from api.errors import AuthorizationError
from api.rate_limit import rate_limit
from api.schemas.settings import (
    DemoResetResponse,
    SettingsResponse,
    SettingsUpdateRequest,
    ThresholdUpdateRequest,
    ThresholdUpdateResponse,
)
from api.security import Principal, require_scope
from config import SETTINGS
from db.database import SupportDatabase
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus

router = APIRouter(tags=["Settings & Demo"])


def _clamp_threshold(raw: float) -> float:
    return round(max(0.30, min(0.95, float(raw))), 2)


def _persist_threshold(
    raw: float,
    *,
    db: SupportDatabase,
    orchestrator: ChatbotOrchestrator,
    event_bus: EventBus,
) -> float:
    clamped = _clamp_threshold(raw)
    db.set_setting("confidence_threshold", clamped)
    orchestrator.scorer.threshold = clamped
    event_bus.publish("threshold_updated", {"confidence_threshold": clamped})
    return clamped


def _build_settings_response(
    request: Request,
    db: SupportDatabase,
    orchestrator: ChatbotOrchestrator,
) -> dict[str, Any]:
    record = db.get_setting_record("confidence_threshold")
    threshold = (
        float(record["value"])
        if record is not None
        else float(orchestrator.scorer.threshold)
    )
    return {
        "confidence_threshold": threshold,
        "enable_demo_endpoints": bool(
            getattr(request.app.state, "enable_demo_endpoints", False)
        ),
        "use_external_llm": bool(SETTINGS.use_external_llm),
        "fine_tuned_model_id": SETTINGS.fine_tuned_model_id,
        "currency_code": SETTINGS.currency_code,
        "currency_symbol": SETTINGS.currency_symbol,
        "updated_at": record["updated_at"] if record is not None else None,
    }


@router.get("/settings", response_model=SettingsResponse)
def get_settings(
    request: Request,
    _principal: Principal = Security(require_scope("settings:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Return persisted and effective runtime configuration settings."""
    return _build_settings_response(request, db, orchestrator)


@router.patch("/settings", response_model=SettingsResponse)
def update_settings(
    request: Request,
    payload: SettingsUpdateRequest = Body(default_factory=SettingsUpdateRequest),
    _principal: Principal = Security(require_scope("settings:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Update persisted runtime settings such as confidence_threshold."""
    if payload.confidence_threshold is not None:
        _persist_threshold(
            payload.confidence_threshold,
            db=db,
            orchestrator=orchestrator,
            event_bus=event_bus,
        )
    return _build_settings_response(request, db, orchestrator)


@router.post("/settings/threshold", response_model=ThresholdUpdateResponse)
def update_threshold(
    payload: ThresholdUpdateRequest = Body(default_factory=ThresholdUpdateRequest),
    _principal: Principal = Security(require_scope("settings:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Clamp and update the runtime confidence escalation threshold."""
    raw = (
        payload.confidence_threshold
        if payload.confidence_threshold is not None
        else orchestrator.scorer.threshold
    )
    clamped = _persist_threshold(
        raw,
        db=db,
        orchestrator=orchestrator,
        event_bus=event_bus,
    )
    return {"confidence_threshold": clamped}


@router.post("/demo/reset", response_model=DemoResetResponse)
def reset_demo(
    request: Request,
    _principal: Principal = Security(require_scope("demo:reset")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Reset conversations, handoffs, alerts, surveys, and feedback back to demo seed state."""
    if not getattr(request.app.state, "enable_demo_endpoints", False):
        raise AuthorizationError("Demo endpoints are disabled")
    db.reset_demo_data()
    orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())
    event_bus.publish("demo_reset", {"status": "reset"})
    return {
        "status": "reset",
        "customers": db.list_customers(),
    }
