"""Real-time customer chat turn endpoint under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Security

from api.dependencies import get_db, get_event_bus, get_orchestrator, get_webhook_service
from api.errors import AuthorizationError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.chat import ChatRequest, ChatResponse
from api.security import Principal, assert_customer_access, require_scope
from db.database import SupportDatabase
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus
from services.webhook_service import WebhookService

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Security(require_scope("chat:write")),
    _rate_limit: None = Depends(rate_limit("chat")),
    db: SupportDatabase = Depends(get_db),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
    webhook_service: WebhookService = Depends(get_webhook_service),
) -> dict[str, Any]:
    """Process a customer message through PII masking, NLU, RAG, confidence scoring, and workflows."""
    assert_customer_access(principal, payload.customer_id)
    prev_handoff = (
        db.get_handoff_by_conversation(payload.conversation_id)
        if payload.conversation_id
        else None
    )
    try:
        result = orchestrator.handle_message(
            customer_id=payload.customer_id,
            message_text=payload.message,
            conversation_id=payload.conversation_id,
        )
    except PermissionError as exc:
        raise AuthorizationError(str(exc)) from exc
    except ValueError as exc:
        raise EntityNotFoundError(str(exc)) from exc

    event_bus.publish(
        "chat_message",
        {
            "conversation_id": result["conversation_id"],
            "customer_id": payload.customer_id,
            "status": result["status"],
        },
    )
    handoff = result.get("handoff")
    if handoff:
        event_bus.publish(
            "handoff_updated",
            {
                "handoff_id": handoff["handoff_id"],
                "conversation_id": result["conversation_id"],
                "customer_id": payload.customer_id,
                "status": handoff["status"],
            },
        )
        is_new_escalation = (
            prev_handoff is None
            or prev_handoff["handoff_id"] != handoff["handoff_id"]
        )
        if is_new_escalation:
            background_tasks.add_task(
                webhook_service.dispatch_event,
                "handoff.escalated",
                {
                    "handoff_id": handoff["handoff_id"],
                    "conversation_id": result["conversation_id"],
                    "customer_id": payload.customer_id,
                    "priority": handoff["priority"],
                    "issue_classification": handoff["issue_classification"],
                    "confidence_score": handoff["confidence_score"],
                    "status": handoff["status"],
                },
            )
    return result
