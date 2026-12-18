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
    CustomerCreateRequest,
    CustomerDeleteResponse,
    CustomerRecordCreateRequest,
    CustomerRecordSchema,
    CustomerRecordUpdateRequest,
    CustomerSchema,
    CustomerUpdateRequest,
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


@router.post("/customers", status_code=201, response_model=CustomerSchema)
def create_customer(
    payload: CustomerCreateRequest,
    _principal: Principal = Security(require_scope("customers:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Create a new customer profile and optional initial operational records."""
    return db.create_customer(payload.model_dump())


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


@router.patch("/customers/{customer_id}", response_model=CustomerSchema)
def update_customer(
    customer_id: str,
    payload: CustomerUpdateRequest,
    _principal: Principal = Security(require_scope("customers:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Partially update a customer profile."""
    updated = db.update_customer(customer_id, **payload.model_dump(exclude_none=True))
    if not updated:
        raise EntityNotFoundError(f"Customer {customer_id} not found")
    return updated


@router.delete("/customers/{customer_id}", response_model=CustomerDeleteResponse)
def delete_customer(
    customer_id: str,
    _principal: Principal = Security(require_scope("customers:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Delete a customer, cascade dependent data, and revoke customer-scoped API keys."""
    if not db.delete_customer(customer_id):
        raise EntityNotFoundError(f"Customer {customer_id} not found")
    return {"deleted": True, "customer_id": customer_id}


@router.get(
    "/customers/{customer_id}/records",
    response_model=PaginatedResponse[CustomerRecordSchema],
)
def list_customer_records(
    customer_id: str,
    pagination: PaginationParams = Depends(),
    principal: Principal = Security(require_scope("customers:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated operational records for a customer."""
    assert_customer_access(principal, customer_id)
    records = db.list_customer_records(customer_id)
    if records is None:
        raise EntityNotFoundError(f"Customer {customer_id} not found")
    items = records[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(records),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.post(
    "/customers/{customer_id}/records",
    status_code=201,
    response_model=CustomerRecordSchema,
)
def create_customer_record(
    customer_id: str,
    payload: CustomerRecordCreateRequest,
    _principal: Principal = Security(require_scope("customers:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Create a new operational record under an existing customer."""
    created = db.create_customer_record(customer_id, payload.model_dump())
    if created is None:
        raise EntityNotFoundError(f"Customer {customer_id} not found")
    return created


@router.patch(
    "/customers/{customer_id}/records/{record_id}",
    response_model=CustomerRecordSchema,
)
def update_customer_record(
    customer_id: str,
    record_id: str,
    payload: CustomerRecordUpdateRequest,
    _principal: Principal = Security(require_scope("customers:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Partially update an operational record belonging to a customer."""
    updated = db.update_customer_record(
        customer_id, record_id, **payload.model_dump(exclude_none=True)
    )
    if updated is None:
        raise EntityNotFoundError(
            f"Record {record_id} for customer {customer_id} not found"
        )
    return updated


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
