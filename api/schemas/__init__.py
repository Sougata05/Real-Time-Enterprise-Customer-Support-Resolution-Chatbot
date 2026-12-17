"""Pydantic v2 schema definitions for the FastAPI layer."""

from __future__ import annotations

from api.schemas.common import ErrorDetail, ErrorEnvelope, PaginatedResponse, PaginationParams
from api.schemas.health import HealthResponse, ModelStatsSchema

__all__ = [
    "ErrorDetail",
    "ErrorEnvelope",
    "HealthResponse",
    "ModelStatsSchema",
    "PaginatedResponse",
    "PaginationParams",
]
