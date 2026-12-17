"""Customer profile and conversation history endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Security

from api.dependencies import get_db
from api.errors import EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.customers import (
    ConversationContextResponse,
    CustomerContextResponse,
    CustomerSchema,
)
from api.security import Principal, assert_customer_access, require_scope
from db.database import SupportDatabase
from ml.sentiment import summarize_sentiment_trajectory

router = APIRouter(tags=["Customers"])


@router.get("/customers", response_model=PaginatedResponse[CustomerSchema])
def list_customers(
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(
        require_scope("customers:read", allowed_roles=("agent", "admin"))
    ),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return a paginated list of seeded/registered customers."""
    all_customers = db.list_customers()
    items = all_customers[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_customers),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.get("/customers/{customer_id}", response_model=CustomerContextResponse)
def get_customer_context(
    customer_id: str,
    principal: Principal = Security(require_scope("customers:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return customer profile, conversations, and proactive alerts."""
    assert_customer_access(principal, customer_id)
    cust = db.get_customer(customer_id)
    if not cust:
        raise EntityNotFoundError(f"Customer {customer_id} not found")
    return {
        "customer": cust,
        "conversations": db.list_conversations(customer_id),
        "proactive_alerts": db.list_proactive_alerts(customer_id),
    }


@router.get("/conversations/{conversation_id}", response_model=ConversationContextResponse)
def get_conversation_context(
    conversation_id: str,
    principal: Principal = Security(require_scope("conversations:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return full conversation transcript, sentiment trajectory, and active handoff."""
    conv = db.get_conversation(conversation_id)
    if not conv:
        raise EntityNotFoundError(f"Conversation {conversation_id} not found")
    assert_customer_access(principal, conv["customer_id"])
    trajectory = summarize_sentiment_trajectory(conv["messages"])
    handoff = db.get_handoff_by_conversation(conversation_id)
    return {
        "conversation": conv,
        "sentiment_trajectory": trajectory,
        "handoff": handoff,
    }
