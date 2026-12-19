"""Pydantic v2 schemas for asynchronous background job responses."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class JobResponse(BaseModel):
    """Background job state and execution result returned by /api/v1/model/retrain and /api/v1/jobs*."""

    job_id: str
    job_type: str
    status: Literal["queued", "running", "succeeded", "failed"]
    result: dict[str, Any] | None = None
    error_message: str = ""
    created_by_key_id: str | None = None
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None
