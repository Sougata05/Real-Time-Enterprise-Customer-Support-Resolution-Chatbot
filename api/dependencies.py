"""FastAPI dependency providers reading runtime singletons from app.state."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from api.schemas.common import PaginationParams
from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus
from services.handoff_service import HandoffService
from services.job_service import JobService
from services.proactive_outreach import ProactiveOutreachEngine
from services.survey_feedback import SurveyFeedbackService
from services.webhook_service import WebhookService


def get_db(request: Request) -> SupportDatabase:
    """Return the SupportDatabase singleton attached to app.state."""
    return request.app.state.db


def get_intent_classifier(request: Request) -> IntentClassifier:
    """Return the IntentClassifier singleton attached to app.state."""
    return request.app.state.intent_clf


def get_orchestrator(request: Request) -> ChatbotOrchestrator:
    """Return the ChatbotOrchestrator singleton attached to app.state."""
    return request.app.state.orchestrator


def get_proactive_engine(request: Request) -> ProactiveOutreachEngine:
    """Return the ProactiveOutreachEngine singleton attached to app.state."""
    return request.app.state.proactive_engine


def get_handoff_service(request: Request) -> HandoffService:
    """Return the HandoffService singleton attached to app.state."""
    return request.app.state.handoff_service


def get_survey_service(request: Request) -> SurveyFeedbackService:
    """Return the SurveyFeedbackService singleton attached to app.state."""
    return request.app.state.survey_service


def get_event_bus(request: Request) -> EventBus:
    """Return the EventBus singleton attached to app.state."""
    return request.app.state.event_bus


def get_job_service(request: Request) -> JobService:
    """Return the JobService singleton attached to app.state."""
    return request.app.state.job_service


def get_webhook_service(request: Request) -> WebhookService:
    """Return the WebhookService singleton attached to app.state."""
    return request.app.state.webhook_service


def get_pagination(params: PaginationParams = Depends()) -> PaginationParams:
    """Return validated limit/offset pagination query parameters."""
    return params


PaginationDep = Annotated[PaginationParams, Depends()]
