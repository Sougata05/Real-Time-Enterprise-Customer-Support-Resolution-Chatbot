"""Pydantic v2 schemas for platform analytics and knowledge-base document listings."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from api.schemas.health import ModelStatsSchema
from api.schemas.surveys import FeedbackRecordSchema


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
