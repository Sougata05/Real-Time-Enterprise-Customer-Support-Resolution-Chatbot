"""Pydantic v2 schemas for customers, orders/records, conversations, and messages."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from api.schemas.handoffs import HandoffSchema
    from api.schemas.proactive import ProactiveAlertSchema


class CustomerRecordSchema(BaseModel):
    """Operational customer record (order, telecom plan, or bank/insurance policy)."""

    record_id: str
    record_type: str
    title: str
    amount: float
    status: str
    eta: str
    payment_status: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class CustomerSchema(BaseModel):
    """Hydrated customer profile with interaction history and operational records."""

    customer_id: str
    name: str
    email: str
    industry: str
    tier: str
    preferred_language: str
    lifetime_value: float
    previous_interactions: list[str] = Field(default_factory=list)
    records: list[CustomerRecordSchema] = Field(default_factory=list)


class MessageSchema(BaseModel):
    """Serialized conversation message (extra='ignore' drops raw metadata_json)."""

    message_id: str
    conversation_id: str
    sender: str
    text: str
    language: str
    intent: str | None = None
    confidence: float | None = None
    sentiment_score: float = 0.0
    anger_score: float = 0.0
    tone_used: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ConversationSummarySchema(BaseModel):
    """Summary metadata for a customer conversation (coerces SQLite 0/1 is_proactive)."""

    conversation_id: str
    customer_id: str
    industry: str
    status: str
    detected_language: str
    current_intent: str | None = None
    current_confidence: float = 0.0
    avg_sentiment: float = 0.0
    escalation_reason: str = ""
    is_proactive: bool = False
    created_at: str
    updated_at: str


class ConversationDetailSchema(ConversationSummarySchema):
    """Detailed conversation view including ordered messages."""

    messages: list[MessageSchema] = Field(default_factory=list)


class SentimentTrajectorySchema(BaseModel):
    """Conversation-level sentiment progression and peak anger metrics."""

    scores: list[float]
    latest_sentiment: float
    avg_sentiment: float
    peak_anger: float
    trajectory: str


class CustomerContextResponse(BaseModel):
    """Response payload for GET /api/v1/customers/{customer_id}."""

    customer: CustomerSchema
    conversations: list[ConversationSummarySchema]
    proactive_alerts: list[ProactiveAlertSchema]


class ConversationContextResponse(BaseModel):
    """Response payload for GET /api/v1/conversations/{conversation_id}."""

    conversation: ConversationDetailSchema
    sentiment_trajectory: SentimentTrajectorySchema
    handoff: HandoffSchema | None = None
