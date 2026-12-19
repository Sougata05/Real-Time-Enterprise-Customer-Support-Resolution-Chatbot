"""Live agent handoff queue, claim, and reply endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, Security

from api.dependencies import (
    get_db,
    get_event_bus,
    get_handoff_service,
    get_webhook_service,
)
from api.errors import DomainConflictError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.handoffs import (
    HandoffClaimRequest,
    HandoffReplyRequest,
    HandoffResponse,
    HandoffSchema,
)
from api.security import Principal, require_scope
from db.database import DatabaseConflictError, SupportDatabase
from services.event_bus import EventBus
from services.handoff_service import HandoffService
from services.webhook_service import WebhookService

router = APIRouter(prefix="/handoffs", tags=["Handoffs"])


@router.get("", response_model=PaginatedResponse[HandoffSchema])
def list_handoffs(
    status: str | None = Query(default=None, description="Optional handoff status filter"),
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("handoffs:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of live-agent handoff tickets."""
    all_handoffs = db.list_handoffs(status=status)
    items = all_handoffs[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_handoffs),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.post("/{handoff_id}/claim", response_model=HandoffResponse)
def claim_handoff(
    handoff_id: str,
    payload: HandoffClaimRequest = Body(default_factory=HandoffClaimRequest),
    _principal: Principal = Security(require_scope("handoffs:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    handoff_service: HandoffService = Depends(get_handoff_service),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Assign a pending handoff ticket to a human specialist."""
    try:
        updated = handoff_service.claim_handoff(handoff_id, payload.agent_name)
    except DatabaseConflictError as exc:
        raise DomainConflictError(str(exc)) from exc
    if not updated:
        raise EntityNotFoundError(f"Handoff {handoff_id} not found")
    event_bus.publish(
        "handoff_updated",
        {
            "handoff_id": handoff_id,
            "conversation_id": updated["conversation_id"],
            "customer_id": updated["customer_id"],
            "status": updated["status"],
        },
    )
    if payload.resolve_ticket:
        background_tasks.add_task(
            webhook_service.dispatch_event,
            "handoff.resolved",
            {
                "handoff_id": handoff_id,
                "conversation_id": updated["conversation_id"],
                "customer_id": updated["customer_id"],
                "assigned_agent": updated["assigned_agent"],
                "status": updated["status"],
                "resolution_notes": updated["resolution_notes"],
            },
        )
    return {"handoff": updated}


@router.post("/{handoff_id}/reply", response_model=HandoffResponse)
def reply_handoff(
    handoff_id: str,
    payload: HandoffReplyRequest,
    background_tasks: BackgroundTasks,
    _principal: Principal = Security(require_scope("handoffs:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    handoff_service: HandoffService = Depends(get_handoff_service),
    event_bus: EventBus = Depends(get_event_bus),
    webhook_service: WebhookService = Depends(get_webhook_service),
) -> dict[str, Any]:
    """Send a human specialist reply and optionally resolve the escalated conversation."""
    try:
        updated = handoff_service.send_agent_reply(
            handoff_id=handoff_id,
            agent_name=payload.agent_name,
            reply_text=payload.reply_text,
            resolve_ticket=payload.resolve_ticket,
            resolution_notes=payload.resolution_notes,
        )
    except DatabaseConflictError as exc:
        raise DomainConflictError(str(exc)) from exc
    if not updated:
        raise EntityNotFoundError(f"Handoff {handoff_id} not found")
    event_bus.publish(
        "chat_message",
        {
            "conversation_id": updated["conversation_id"],
            "customer_id": updated["customer_id"],
            "sender": "human_agent",
            "status": "agent_resolved" if payload.resolve_ticket else "escalated",
        },
    )
    event_bus.publish(
        "handoff_updated",
        {
            "handoff_id": handoff_id,
            "conversation_id": updated["conversation_id"],
            "customer_id": updated["customer_id"],
            "status": updated["status"],
        },
    )
    if payload.resolve_ticket:
        background_tasks.add_task(
            webhook_service.dispatch_event,
            "handoff.resolved",
            {
                "handoff_id": handoff_id,
                "conversation_id": updated["conversation_id"],
                "customer_id": updated["customer_id"],
                "assigned_agent": updated["assigned_agent"],
                "status": updated["status"],
                "resolution_notes": updated["resolution_notes"],
            },
        )
    return {"handoff": updated}
