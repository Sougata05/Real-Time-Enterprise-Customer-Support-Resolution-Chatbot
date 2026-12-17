"""Real-time customer chat turn endpoint under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Security

from api.dependencies import get_event_bus, get_orchestrator
from api.errors import AuthorizationError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.chat import ChatRequest, ChatResponse
from api.security import Principal, assert_customer_access, require_scope
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus

router = APIRouter(tags=["Chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    principal: Principal = Security(require_scope("chat:write")),
    _rate_limit: None = Depends(rate_limit("chat")),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any]:
    """Process a customer message through PII masking, NLU, RAG, confidence scoring, and workflows."""
    assert_customer_access(principal, payload.customer_id)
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
    if result.get("handoff"):
        event_bus.publish(
            "handoff_updated",
            {
                "handoff_id": result["handoff"]["handoff_id"],
                "conversation_id": result["conversation_id"],
                "customer_id": payload.customer_id,
                "status": result["handoff"]["status"],
            },
        )
    return result
