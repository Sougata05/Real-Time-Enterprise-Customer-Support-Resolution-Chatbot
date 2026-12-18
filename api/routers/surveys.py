"""CSAT survey submission and intent model retraining endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Security

from api.dependencies import get_db, get_survey_service
from api.errors import DomainConflictError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.surveys import RetrainResponse, SurveyRequest, SurveyResponse
from api.security import Principal, assert_customer_access, require_scope
from db.database import DatabaseConflictError, SupportDatabase
from services.survey_feedback import SurveyFeedbackService

router = APIRouter(tags=["Surveys & Model"])


@router.post("/surveys", response_model=SurveyResponse)
def submit_survey(
    payload: SurveyRequest,
    principal: Principal = Security(require_scope("surveys:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    survey_service: SurveyFeedbackService = Depends(get_survey_service),
) -> dict[str, Any]:
    """Submit a post-resolution CSAT survey and capture labeled retraining feedback."""
    conv = db.get_conversation(payload.conversation_id)
    if not conv:
        raise EntityNotFoundError(f"Conversation {payload.conversation_id} not found")
    assert_customer_access(principal, conv["customer_id"])
    try:
        return survey_service.submit_survey(
            conversation_id=payload.conversation_id,
            csat_score=payload.csat_score,
            resolved_confirmed=payload.resolved_confirmed,
            comment=payload.comment,
            corrected_intent=payload.corrected_intent,
        )
    except DatabaseConflictError as exc:
        raise DomainConflictError(str(exc)) from exc
    except ValueError as exc:
        raise EntityNotFoundError(str(exc)) from exc


@router.post("/model/retrain", response_model=RetrainResponse)
def retrain_model(
    _principal: Principal = Security(require_scope("model:retrain")),
    _rate_limit: None = Depends(rate_limit("retrain")),
    survey_service: SurveyFeedbackService = Depends(get_survey_service),
) -> dict[str, Any]:
    """Incorporate unused feedback records and retrain the local intent classifier."""
    return survey_service.retrain_from_feedback()
