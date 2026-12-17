"""Pydantic v2 schemas for API key creation, listing, and revocation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class APIKeyCreateRequest(BaseModel):
    """Payload for minting a new role-scoped API key."""

    name: str = Field(min_length=1, max_length=120)
    role: Literal["customer", "agent", "admin"]
    customer_id: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_customer_binding(self) -> APIKeyCreateRequest:
        if self.role == "customer" and not self.customer_id:
            raise ValueError("customer_id is required when role is 'customer'")
        if self.role != "customer" and self.customer_id is not None:
            raise ValueError("customer_id is only allowed when role is 'customer'")
        return self


class APIKeySummarySchema(BaseModel):
    """Public metadata view for a persisted API key without secret hash."""

    key_id: str
    key_prefix: str
    name: str
    role: Literal["customer", "agent", "admin"]
    scopes: list[str]
    customer_id: str | None = None
    is_active: bool
    created_at: str
    last_used_at: str | None = None
    revoked_at: str | None = None


class APIKeyCreateResponse(APIKeySummarySchema):
    """One-time creation response containing the plaintext API key."""

    api_key: str


class APIKeyRevokeResponse(BaseModel):
    """Response confirming soft revocation of an API key."""

    revoked: bool
    key: APIKeySummarySchema
