"""Shared Pydantic v2 schemas for error envelopes and pagination."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    """Structured error payload inside the standard ErrorEnvelope."""

    code: str
    message: str
    details: Any | None = None
    request_id: str


class ErrorEnvelope(BaseModel):
    """Uniform JSON error response envelope for all HTTP 4xx and 5xx responses."""

    error: ErrorDetail


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic pagination container for collection endpoints."""

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class PaginationParams:
    """FastAPI dependency capturing limit and offset query parameters."""

    def __init__(
        self,
        limit: int = Query(default=20, ge=1, le=100, description="Maximum items per page"),
        offset: int = Query(default=0, ge=0, description="Number of items to skip"),
    ) -> None:
        self.limit = limit
        self.offset = offset
