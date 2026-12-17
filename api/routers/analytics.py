"""Platform analytics and knowledge-base document endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Security

from api.dependencies import get_db, get_intent_classifier, get_orchestrator
from api.rate_limit import rate_limit
from api.schemas.analytics import AnalyticsResponse, KBDocSchema
from api.schemas.common import PaginatedResponse, PaginationParams
from api.security import Principal, require_scope
from data.seed_data import RESOLUTION_WORKFLOWS
from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from services.chatbot_orchestrator import ChatbotOrchestrator

router = APIRouter(tags=["Analytics & Knowledge Base"])


@router.get("/analytics", response_model=AnalyticsResponse)
def analytics(
    _principal: Principal = Security(require_scope("analytics:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    intent_clf: IntentClassifier = Depends(get_intent_classifier),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Return platform KPIs, intent model metrics, confidence threshold, and feedback records."""
    return {
        "summary": db.get_analytics_summary(),
        "model_stats": intent_clf.training_stats,
        "confidence_threshold": orchestrator.scorer.threshold,
        "feedback_records": db.list_feedback_records(),
    }


@router.get("/kb/docs", response_model=PaginatedResponse[KBDocSchema])
def list_kb_docs(
    industry: str | None = Query(default=None, description="Optional industry vertical filter"),
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("kb:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    orchestrator: ChatbotOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Return a paginated list of product policy documents with linked workflows."""
    docs = [
        {
            **doc,
            "workflow": RESOLUTION_WORKFLOWS.get(doc["intent"], {}),
        }
        for doc in orchestrator.rag.docs
        if not industry or doc["industry"] == industry
    ]
    items = docs[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(docs),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }
