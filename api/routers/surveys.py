"""CSAT survey submission and intent model retraining endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Security

from api.dependencies import (
    get_db,
    get_job_service,
    get_survey_service,
    get_webhook_service,
)
from api.errors import DomainConflictError, EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.jobs import JobResponse
from api.schemas.surveys import SurveyRequest, SurveyResponse
from api.security import Principal, assert_customer_access, require_scope
from db.database import DatabaseConflictError, SupportDatabase
from services.job_service import JobService
from services.survey_feedback import SurveyFeedbackService
from services.webhook_service import WebhookService

router = APIRouter(tags=["Surveys & Model"])


@router.post("/surveys", response_model=SurveyResponse)
def submit_survey(
    payload: SurveyRequest,
    background_tasks: BackgroundTasks,
    principal: Principal = Security(require_scope("surveys:write")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
    survey_service: SurveyFeedbackService = Depends(get_survey_service),
    webhook_service: WebhookService = Depends(get_webhook_service),
) -> dict[str, Any]:
    """Submit a post-resolution CSAT survey and capture labeled retraining feedback."""
    conv = db.get_conversation(payload.conversation_id)
    if not conv:
        raise EntityNotFoundError(f"Conversation {payload.conversation_id} not found")
    assert_customer_access(principal, conv["customer_id"])
    try:
        result = survey_service.submit_survey(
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
    background_tasks.add_task(
        webhook_service.dispatch_event,
        "survey.submitted",
        {
            "survey": result["survey"],
            "feedback_recorded": result["feedback_recorded"],
        },
    )
    return result


@router.post("/model/retrain", status_code=202, response_model=JobResponse)
def retrain_model(
    background_tasks: BackgroundTasks,
    principal: Principal = Security(require_scope("model:retrain")),
    _rate_limit: None = Depends(rate_limit("retrain")),
    job_service: JobService = Depends(get_job_service),
) -> dict[str, Any]:
    """Enqueue an asynchronous intent model retraining job and return HTTP 202."""
    job = job_service.enqueue_retrain_job(created_by_key_id=principal.key_id)
    background_tasks.add_task(job_service.run_retrain_job, job["job_id"])
    return job
