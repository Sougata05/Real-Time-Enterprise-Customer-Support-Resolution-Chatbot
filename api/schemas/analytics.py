"""Pydantic v2 schemas for platform analytics and knowledge-base document listings."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from api.schemas.health import ModelStatsSchema
from api.schemas.surveys import FeedbackRecordSchema

_ALLOWED_RISK_LEVELS = frozenset({"low", "medium", "high", "critical"})


def _strip_required(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Field must not be blank")
    return stripped


class AnalyticsSummarySchema(BaseModel):
    """Aggregate KPIs across conversations, handoffs, proactive alerts, and CSAT."""

    total_conversations: int
    autonomous_resolved: int
    escalated_conversations: int
    autonomous_resolution_rate: float
    pending_handoffs: int
    proactive_outreach_count: int
    avg_csat: float | None = None
    survey_count: int
    feedback_total: int
    feedback_pending_retrain: int
    languages: dict[str, int]
    industries: dict[str, int]


class AnalyticsResponse(BaseModel):
    """Response payload for GET /api/v1/analytics."""

    summary: AnalyticsSummarySchema
    model_stats: ModelStatsSchema
    confidence_threshold: float
    feedback_records: list[FeedbackRecordSchema]


class KBDocSchema(BaseModel):
    """Knowledge-base policy document and linked resolution workflow."""

    doc_id: str
    title: str
    content: str
    intent: str
    industry: str
    workflow: dict[str, Any] = Field(default_factory=dict)


class KBDocCreateRequest(BaseModel):
    """Request payload for POST /api/v1/kb/docs."""

    doc_id: str = Field(min_length=1, max_length=64)
    industry: str = Field(min_length=1, max_length=64)
    intent: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=8000)

    @field_validator("doc_id", "industry", "intent", "title", "content")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        return _strip_required(value)


class KBDocUpdateRequest(BaseModel):
    """Request payload for PUT /api/v1/kb/docs/{doc_id}."""

    industry: str = Field(min_length=1, max_length=64)
    intent: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=256)
    content: str = Field(min_length=1, max_length=8000)

    @field_validator("industry", "intent", "title", "content")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        return _strip_required(value)


class KBDocDeleteResponse(BaseModel):
    """Response payload for DELETE /api/v1/kb/docs/{doc_id}."""

    deleted: bool
    doc_id: str


class WorkflowSchema(BaseModel):
    """Resolution workflow metadata and step playbook for an intent."""

    intent: str
    workflow_id: str
    autonomous_eligible: bool
    risk_level: str
    steps: list[str] = Field(default_factory=list)


class WorkflowCreateRequest(BaseModel):
    """Request payload for POST /api/v1/workflows."""

    intent: str = Field(min_length=1, max_length=100)
    workflow_id: str = Field(min_length=1, max_length=64)
    autonomous_eligible: bool = True
    risk_level: str = "low"
    steps: list[str] = Field(default_factory=list)

    @field_validator("intent", "workflow_id")
    @classmethod
    def _validate_identifiers(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("risk_level")
    @classmethod
    def _validate_risk_level(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _ALLOWED_RISK_LEVELS:
            raise ValueError("risk_level must be one of: low, medium, high, critical")
        return normalized

    @field_validator("steps")
    @classmethod
    def _validate_steps(cls, value: list[str]) -> list[str]:
        return [_strip_required(step) for step in value]


class WorkflowUpdateRequest(BaseModel):
    """Request payload for PUT /api/v1/workflows/{intent}."""

    workflow_id: str = Field(min_length=1, max_length=64)
    autonomous_eligible: bool
    risk_level: str
    steps: list[str] = Field(default_factory=list)

    @field_validator("workflow_id")
    @classmethod
    def _validate_workflow_id(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("risk_level")
    @classmethod
    def _validate_risk_level(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _ALLOWED_RISK_LEVELS:
            raise ValueError("risk_level must be one of: low, medium, high, critical")
        return normalized

    @field_validator("steps")
    @classmethod
    def _validate_steps(cls, value: list[str]) -> list[str]:
        return [_strip_required(step) for step in value]


class WorkflowDeleteResponse(BaseModel):
    """Response payload for DELETE /api/v1/workflows/{intent}."""

    deleted: bool
    intent: str
