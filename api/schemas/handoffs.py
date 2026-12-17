"""Pydantic v2 schemas for live agent handoffs and specialist replies."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from api.schemas.customers import CustomerSchema, SentimentTrajectorySchema


class TranscriptEntrySchema(BaseModel):
    """Single message entry inside a handoff transcript."""

    sender: str
    text: str
    language: str
    sentiment_score: float
    anger_score: float
    created_at: str


class HandoffSchema(BaseModel):
    """Full live-agent handoff package with context, transcript, and suggested actions."""

    handoff_id: str
    conversation_id: str
    customer_id: str
    status: str
    priority: str
    assigned_agent: str
    issue_classification: str
    confidence_score: float
    confidence_breakdown: dict[str, Any] = Field(default_factory=dict)
    sentiment_summary: SentimentTrajectorySchema
    customer_profile: CustomerSchema
    transcript: list[TranscriptEntrySchema] = Field(default_factory=list)
    suggested_resolution: str
    draft_agent_reply: str
    resolution_notes: str = ""
    created_at: str
    updated_at: str


class HandoffClaimRequest(BaseModel):
    """Request payload for POST /api/v1/handoffs/{handoff_id}/claim."""

    agent_name: str = Field(default="Senior Specialist", min_length=1, max_length=100)

    @field_validator("agent_name")
    @classmethod
    def _normalize_agent_name(cls, value: str) -> str:
        stripped = value.strip()
        return stripped if stripped else "Senior Specialist"


class HandoffReplyRequest(BaseModel):
    """Request payload for POST /api/v1/handoffs/{handoff_id}/reply."""

    agent_name: str = Field(default="Senior Specialist", max_length=100)
    reply_text: str = Field(min_length=1)
    resolve_ticket: bool = False
    resolution_notes: str = ""

    @field_validator("agent_name")
    @classmethod
    def _normalize_agent_name(cls, value: str) -> str:
        stripped = value.strip()
        return stripped if stripped else "Senior Specialist"

    @field_validator("reply_text")
    @classmethod
    def _validate_reply_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("reply_text must not be empty")
        return stripped

    @field_validator("resolution_notes")
    @classmethod
    def _strip_resolution_notes(cls, value: str) -> str:
        return value.strip()


class HandoffResponse(BaseModel):
    """Response payload wrapping an updated handoff record."""

    handoff: HandoffSchema
