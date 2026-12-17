"""Pydantic v2 schemas for chat turns, intent/sentiment predictions, RAG, and workflows."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from api.schemas.customers import MessageSchema, SentimentTrajectorySchema
from api.schemas.handoffs import HandoffSchema


class IntentCandidateSchema(BaseModel):
    """Candidate intent probability emitted by the intent classifier."""

    intent: str
    probability: float


class IntentResultSchema(BaseModel):
    """Intent prediction result with normalized text and top candidates."""

    intent: str
    probability: float
    normalized_text: str
    top_candidates: list[IntentCandidateSchema] = Field(default_factory=list)


class SentimentResultSchema(BaseModel):
    """Real-time sentiment, anger, urgency, and tone recommendation."""

    sentiment_score: float
    anger_score: float
    urgency_score: float
    label: str
    recommended_tone: str


class ConfidenceAssessmentSchema(BaseModel):
    """Resolution confidence score and escalation decision."""

    score: float
    threshold: float
    should_escalate: bool
    escalation_reason: str = ""
    breakdown: dict[str, Any] = Field(default_factory=dict)


class RagDocSchema(BaseModel):
    """Retrieved knowledge-base policy document with similarity score and workflow."""

    doc_id: str
    title: str
    content: str
    intent: str
    industry: str
    similarity: float
    workflow: dict[str, Any] = Field(default_factory=dict)


class WorkflowResultSchema(BaseModel):
    """Outcome of executing an autonomous resolution workflow."""

    resolved: bool
    action_taken: str
    record_id: str
    summary: str


class ChatRequest(BaseModel):
    """Request payload for POST /api/v1/chat."""

    customer_id: str = Field(min_length=1)
    message: str = Field(min_length=1)
    conversation_id: str | None = None

    @field_validator("customer_id", "message")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank")
        return stripped

    @field_validator("conversation_id")
    @classmethod
    def _strip_optional_conversation_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class ChatResponse(BaseModel):
    """Response payload for POST /api/v1/chat covering standard and escalated turns."""

    conversation_id: str
    status: str
    language: str
    language_name: str
    intent: IntentResultSchema
    sentiment: SentimentResultSchema
    sentiment_trajectory: SentimentTrajectorySchema
    confidence: ConfidenceAssessmentSchema
    user_message: MessageSchema
    bot_message: MessageSchema
    handoff: HandoffSchema | None = None
    pii_redactions: list[str] = Field(default_factory=list)
    trigger_survey: bool = False
    backend: str
    rag_docs: list[RagDocSchema] = Field(default_factory=list)
    workflow_result: WorkflowResultSchema | None = None
