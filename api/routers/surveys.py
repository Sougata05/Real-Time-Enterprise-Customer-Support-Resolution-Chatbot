"""CSAT survey submission and intent model retraining endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from api.dependencies import get_survey_service
from api.errors import EntityNotFoundError
from api.schemas.surveys import RetrainResponse, SurveyRequest, SurveyResponse
from services.survey_feedback import SurveyFeedbackService

router = APIRouter(tags=["Surveys & Model"])


@router.post("/surveys", response_model=SurveyResponse)
def submit_survey(
    payload: SurveyRequest,
    survey_service: SurveyFeedbackService = Depends(get_survey_service),
) -> dict[str, Any]:
    """Submit a post-resolution CSAT survey and capture labeled retraining feedback."""
    try:
        return survey_service.submit_survey(
            conversation_id=payload.conversation_id,
            csat_score=payload.csat_score,
            resolved_confirmed=payload.resolved_confirmed,
            comment=payload.comment,
            corrected_intent=payload.corrected_intent,
        )
    except ValueError as exc:
        raise EntityNotFoundError(str(exc)) from exc


@router.post("/model/retrain", response_model=RetrainResponse)
def retrain_model(
    survey_service: SurveyFeedbackService = Depends(get_survey_service),
) -> dict[str, Any]:
    """Incorporate unused feedback records and retrain the local intent classifier."""
    return survey_service.retrain_from_feedback()
