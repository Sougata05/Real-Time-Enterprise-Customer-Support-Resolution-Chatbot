"""Admin outbound webhook management and delivery log endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Security

from api.dependencies import get_db, get_webhook_service
from api.errors import DomainValidationError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.webhooks import (
    WebhookCreateRequest,
    WebhookCreateResponse,
    WebhookDeleteResponse,
    WebhookDeliverySchema,
    WebhookSummarySchema,
)
from api.security import Principal, require_scope
from db.database import SupportDatabase
from services.webhook_service import WebhookService

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.post("", status_code=201, response_model=WebhookCreateResponse)
def create_webhook(
    payload: WebhookCreateRequest,
    principal: Principal = Security(require_scope("webhooks:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    webhook_service: WebhookService = Depends(get_webhook_service),
) -> dict[str, Any]:
    """Register a new outbound webhook subscription and return its signing secret once."""
    try:
        return webhook_service.register_webhook(
            url=payload.url,
            events=list(payload.events),
            description=payload.description,
            created_by_key_id=principal.key_id,
        )
    except ValueError as exc:
        raise DomainValidationError(str(exc)) from exc


@router.get("", response_model=PaginatedResponse[WebhookSummarySchema])
def list_webhooks(
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("webhooks:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated webhook subscriptions without exposing signing secrets."""
    all_webhooks = db.list_webhooks()
    sliced = all_webhooks[pagination.offset : pagination.offset + pagination.limit]
    items = [{k: v for k, v in item.items() if k != "secret"} for item in sliced]
    return {
        "items": items,
        "total": len(all_webhooks),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.delete("/{webhook_id}", response_model=WebhookDeleteResponse)
def delete_webhook(
    webhook_id: str,
    _principal: Principal = Security(require_scope("webhooks:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Delete an outbound webhook subscription and its delivery history."""
    if not db.delete_webhook(webhook_id):
        raise EntityNotFoundError(f"Webhook {webhook_id} not found")
    return {"deleted": True, "webhook_id": webhook_id}


@router.get("/{webhook_id}/deliveries", response_model=PaginatedResponse[WebhookDeliverySchema])
def list_webhook_deliveries(
    webhook_id: str,
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("webhooks:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated outbound delivery logs for a specific webhook subscription."""
    if db.get_webhook(webhook_id) is None:
        raise EntityNotFoundError(f"Webhook {webhook_id} not found")
    all_deliveries = db.list_webhook_deliveries(webhook_id)
    items = all_deliveries[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_deliveries),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }
