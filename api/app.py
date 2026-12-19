"""FastAPI application factory wiring state, middleware, exception handlers, and routers."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from api.errors import register_exception_handlers
from api.middleware import PayloadLimitMiddleware, RequestContextMiddleware
from api.rate_limit import InMemoryRateLimiter
from api.routers import v1_router
from api.routers.ui import create_ui_router
from config import BASE_DIR, SETTINGS
from db.database import SupportDatabase
from ml.intent_model import IntentClassifier
from services.chatbot_orchestrator import ChatbotOrchestrator
from services.event_bus import EventBus
from services.handoff_service import HandoffService
from services.job_service import JobService
from services.proactive_outreach import ProactiveOutreachEngine
from services.survey_feedback import SurveyFeedbackService
from services.webhook_service import WebhookService


def _configure_logging() -> None:
    api_logger = logging.getLogger("resolveai.api")
    if not api_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        api_logger.addHandler(handler)
        api_logger.propagate = False
    level = getattr(logging, SETTINGS.log_level.upper(), logging.INFO)
    api_logger.setLevel(level)


def create_app(
    db_path: str | Path | None = None,
    confidence_threshold: float | None = None,
    model_path: str | Path | None = None,
    enable_demo_endpoints: bool | None = None,
    rate_limit_overrides: dict[str, int] | None = None,
    webhook_transport: httpx.AsyncBaseTransport | None = None,
    serve_web_ui: bool | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    _configure_logging()

    app = FastAPI(
        title=SETTINGS.app_name,
        version="1.0.0",
        description="Enterprise Customer Support & Resolution API",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    db = SupportDatabase(Path(db_path)) if db_path else SupportDatabase()
    persisted_threshold = db.get_setting("confidence_threshold")
    if confidence_threshold is not None:
        effective_threshold = float(confidence_threshold)
        if persisted_threshold is None:
            db.set_setting("confidence_threshold", effective_threshold)
    elif persisted_threshold is not None:
        effective_threshold = float(persisted_threshold)
    else:
        effective_threshold = SETTINGS.confidence_threshold
        db.set_setting("confidence_threshold", effective_threshold)

    db.ensure_bootstrap_keys(
        pepper=SETTINGS.api_key_pepper,
        admin_key=SETTINGS.bootstrap_admin_api_key,
        agent_key=SETTINGS.bootstrap_agent_api_key,
        customer_key=SETTINGS.bootstrap_customer_api_key,
        customer_id=SETTINGS.bootstrap_customer_id,
    )
    intent_clf = IntentClassifier(model_path=Path(model_path)) if model_path else IntentClassifier()
    orchestrator = ChatbotOrchestrator(
        db=db,
        intent_classifier=intent_clf,
        confidence_threshold=effective_threshold,
    )
    proactive_engine = ProactiveOutreachEngine(db=db)
    handoff_service = HandoffService(db=db)
    survey_service = SurveyFeedbackService(db=db, intent_classifier=intent_clf)
    event_bus = EventBus()
    job_service = JobService(db=db, survey_service=survey_service, event_bus=event_bus)
    webhook_service = WebhookService(
        db=db,
        allow_private_urls=SETTINGS.allow_private_webhook_urls,
        timeout_seconds=SETTINGS.webhook_timeout_seconds,
        max_attempts=SETTINGS.webhook_max_attempts,
        transport=webhook_transport,
    )

    app.state.db = db
    app.state.intent_clf = intent_clf
    app.state.orchestrator = orchestrator
    app.state.proactive_engine = proactive_engine
    app.state.handoff_service = handoff_service
    app.state.survey_service = survey_service
    app.state.event_bus = event_bus
    app.state.job_service = job_service
    app.state.webhook_service = webhook_service
    app.state.enable_demo_endpoints = (
        SETTINGS.enable_demo_endpoints
        if enable_demo_endpoints is None
        else enable_demo_endpoints
    )
    effective_serve_web_ui = (
        SETTINGS.serve_web_ui if serve_web_ui is None else bool(serve_web_ui)
    )
    app.state.serve_web_ui = effective_serve_web_ui
    limits = {
        "default": SETTINGS.rate_limit_default_requests,
        "chat": SETTINGS.rate_limit_chat_requests,
        "retrain": SETTINGS.rate_limit_retrain_requests,
    }
    if rate_limit_overrides:
        limits.update(rate_limit_overrides)
    app.state.rate_limit_overrides = dict(rate_limit_overrides or {})
    app.state.rate_limiter = InMemoryRateLimiter(
        enabled=SETTINGS.rate_limit_enabled,
        window_seconds=SETTINGS.rate_limit_window_seconds,
        limits=limits,
    )

    # Middleware onion order: last registered executes outermost on incoming requests.
    app.add_middleware(PayloadLimitMiddleware, max_bytes=SETTINGS.max_request_bytes)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=SETTINGS.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(v1_router)

    if effective_serve_web_ui:
        app.include_router(create_ui_router())
        app.mount(
            "/static",
            StaticFiles(directory=str(BASE_DIR / "static")),
            name="static",
        )

    return app
