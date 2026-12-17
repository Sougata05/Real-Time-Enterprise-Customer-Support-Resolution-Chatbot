"""Real-time Server-Sent Events (SSE) stream endpoint under /api/v1."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from api.dependencies import get_event_bus
from services.event_bus import EventBus

router = APIRouter(tags=["Real-Time Stream"])


@router.get("/stream")
def stream_events(
    event_bus: EventBus = Depends(get_event_bus),
) -> StreamingResponse:
    """Stream live EventBus notifications using Server-Sent Events."""
    return StreamingResponse(
        event_bus.stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
