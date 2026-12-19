"""Real-time Server-Sent Events (SSE) stream endpoint under /api/v1."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Security
from fastapi.responses import StreamingResponse

from api.dependencies import get_event_bus
from api.rate_limit import rate_limit
from api.security import Principal, require_scope
from services.event_bus import EventBus

router = APIRouter(tags=["Real-Time Stream"])


@router.get("/stream")
async def stream_events(
    request: Request,
    principal: Principal = Security(require_scope("stream:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    event_bus: EventBus = Depends(get_event_bus),
) -> StreamingResponse:
    """Stream live EventBus notifications using Server-Sent Events."""
    scoped_customer_id = principal.customer_id if principal.role == "customer" else None
    return StreamingResponse(
        event_bus.stream_async(
            customer_id=scoped_customer_id,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
