"""System health endpoint under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import get_intent_classifier, get_orchestrator
from api.rate_limit import rate_limit_ip
from api.schemas.health import HealthResponse
from config import SETTINGS
from ml.intent_model import IntentClassifier
from services.chatbot_orchestrator import ChatbotOrchestrator

router = APIRouter(tags=["System"])


@router.get(
    "/health",
    response_model=HealthResponse,
    dependencies=[Depends(rate_limit_ip("default"))],
)
def health(
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
    intent_clf: IntentClassifier = Depends(get_intent_classifier),
) -> dict[str, Any]:
    """Return service health, active NLG backend, model stats, and platform metadata."""
    return {
        "status": "ok",
        "app_name": SETTINGS.app_name,
        "confidence_threshold": orchestrator.scorer.threshold,
        "backend": orchestrator.adapter.active_backend,
        "model_stats": intent_clf.training_stats,
        "industries": SETTINGS.industries,
        "supported_languages": list(SETTINGS.supported_languages),
    }
