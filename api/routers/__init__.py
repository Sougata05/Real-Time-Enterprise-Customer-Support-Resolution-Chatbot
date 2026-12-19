"""Versioned /api/v1 router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from api.routers.analytics import router as analytics_router
from api.routers.chat import router as chat_router
from api.routers.customers import router as customers_router
from api.routers.handoffs import router as handoffs_router
from api.routers.health import router as health_router
from api.routers.jobs import router as jobs_router
from api.routers.keys import router as keys_router
from api.routers.proactive import router as proactive_router
from api.routers.settings import router as settings_router
from api.routers.stream import router as stream_router
from api.routers.surveys import router as surveys_router
from api.routers.webhooks import router as webhooks_router
from api.schemas.common import ErrorEnvelope

v1_router = APIRouter(
    prefix="/api/v1",
    responses={
        400: {"model": ErrorEnvelope},
        401: {"model": ErrorEnvelope},
        403: {"model": ErrorEnvelope},
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
        429: {"model": ErrorEnvelope},
        500: {"model": ErrorEnvelope},
    },
)
v1_router.include_router(health_router)
v1_router.include_router(keys_router)
v1_router.include_router(chat_router)
v1_router.include_router(customers_router)
v1_router.include_router(handoffs_router)
v1_router.include_router(proactive_router)
v1_router.include_router(surveys_router)
v1_router.include_router(jobs_router)
v1_router.include_router(analytics_router)
v1_router.include_router(settings_router)
v1_router.include_router(stream_router)
v1_router.include_router(webhooks_router)
