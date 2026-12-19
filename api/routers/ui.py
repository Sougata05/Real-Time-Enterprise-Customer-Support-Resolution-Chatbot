"""Optional Jinja2 web UI router serving GET /."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates

from config import BASE_DIR, SETTINGS


def create_ui_router() -> APIRouter:
    """Build the web UI router excluded from OpenAPI documentation."""
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    router = APIRouter(include_in_schema=False)

    @router.get("/")
    def index(request: Request) -> Response:
        orchestrator = getattr(request.app.state, "orchestrator", None)
        scorer = getattr(orchestrator, "scorer", None)
        live_threshold = float(
            getattr(scorer, "threshold", SETTINGS.confidence_threshold)
        )
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "settings": SETTINGS,
                "confidence_threshold": live_threshold,
            },
        )

    return router
