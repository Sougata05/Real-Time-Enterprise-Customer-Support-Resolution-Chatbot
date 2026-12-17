"""Admin API key management endpoints under /api/v1/keys."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Security

from api.dependencies import get_db
from api.errors import DomainValidationError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.keys import (
    APIKeyCreateRequest,
    APIKeyCreateResponse,
    APIKeyRevokeResponse,
    APIKeySummarySchema,
)
from api.security import Principal, ROLE_SCOPES, require_scope
from config import SETTINGS
from db.database import SupportDatabase

router = APIRouter(prefix="/keys", tags=["API Keys"])


@router.post("", status_code=201, response_model=APIKeyCreateResponse)
def create_api_key(
    payload: APIKeyCreateRequest,
    _principal: Principal = Security(require_scope("keys:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Mint a new hashed API key and return its plaintext token once."""
    cleaned_name = payload.name.strip()
    if not cleaned_name:
        raise DomainValidationError("API key name must not be empty")

    if payload.role == "customer":
        assert payload.customer_id is not None
        if not db.get_customer(payload.customer_id):
            raise EntityNotFoundError(f"Customer {payload.customer_id} not found")

    return db.create_api_key(
        name=cleaned_name,
        role=payload.role,
        scopes=sorted(ROLE_SCOPES[payload.role]),
        customer_id=payload.customer_id,
        pepper=SETTINGS.api_key_pepper,
    )


@router.get("", response_model=PaginatedResponse[APIKeySummarySchema])
def list_api_keys(
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("keys:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Return paginated API key metadata without exposing key hashes."""
    all_keys = db.list_api_keys(include_revoked=True)
    items = all_keys[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_keys),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.delete("/{key_id}", response_model=APIKeyRevokeResponse)
def revoke_api_key(
    key_id: str,
    principal: Principal = Security(require_scope("keys:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Soft-revoke an API key by ID while preventing admin self-lockout."""
    if key_id == principal.key_id:
        raise DomainValidationError("Cannot revoke the currently active API key")

    revoked = db.revoke_api_key(key_id)
    if revoked is None:
        raise EntityNotFoundError(f"API key {key_id} not found")

    return {"revoked": True, "key": revoked}
