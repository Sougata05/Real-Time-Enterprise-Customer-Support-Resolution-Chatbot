"""Background job inspection endpoints under /api/v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Security

from api.dependencies import get_db
from api.errors import EntityNotFoundError
from api.rate_limit import rate_limit
from api.schemas.common import PaginatedResponse, PaginationParams
from api.schemas.jobs import JobResponse
from api.security import Principal, require_scope
from db.database import SupportDatabase

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get("", response_model=PaginatedResponse[JobResponse])
def list_jobs(
    status: str | None = Query(default=None, description="Optional job status filter"),
    pagination: PaginationParams = Depends(),
    _principal: Principal = Security(require_scope("jobs:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """List background jobs ordered newest-first with optional status filter."""
    all_jobs = db.list_jobs(status=status)
    items = all_jobs[pagination.offset : pagination.offset + pagination.limit]
    return {
        "items": items,
        "total": len(all_jobs),
        "limit": pagination.limit,
        "offset": pagination.offset,
    }


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: str,
    _principal: Principal = Security(require_scope("jobs:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    db: SupportDatabase = Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single background job status and execution result by job_id."""
    job = db.get_job(job_id)
    if job is None:
        raise EntityNotFoundError(f"Job {job_id} not found")
    return job
