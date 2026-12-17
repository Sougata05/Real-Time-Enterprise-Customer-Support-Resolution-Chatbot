"""Versioned /api/v1 router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from api.routers.health import router as health_router
from api.schemas.common import ErrorEnvelope

v1_router = APIRouter(
    prefix="/api/v1",
    responses={
        400: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        500: {"model": ErrorEnvelope},
    },
)
v1_router.include_router(health_router)
