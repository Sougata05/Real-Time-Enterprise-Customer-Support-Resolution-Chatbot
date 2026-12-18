"""Pydantic v2 schemas for customers, orders/records, conversations, and messages."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, field_validator

if TYPE_CHECKING:
    from api.schemas.handoffs import HandoffSchema
    from api.schemas.proactive import ProactiveAlertSchema


def _strip_required_str(value: str, *, min_len: int = 1) -> str:
    stripped = value.strip()
    if len(stripped) < min_len:
        raise ValueError(f"Field must be at least {min_len} non-whitespace character(s)")
    return stripped


class CustomerRecordCreateRequest(BaseModel):
    """Request payload for creating an operational customer record."""

    record_id: str = Field(min_length=1, max_length=64)
    record_type: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=256)
    amount: float = 0.0
    status: str = Field(min_length=1, max_length=64)
    eta: str = ""
    payment_status: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("record_id", "record_type", "title", "status")
    @classmethod
    def _validate_required_fields(cls, value: str) -> str:
        return _strip_required_str(value)

    @field_validator("eta", "payment_status")
    @classmethod
    def _strip_optional_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("amount")
    @classmethod
    def _validate_finite_amount(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("amount must be a finite number")
        return float(value)


class CustomerRecordUpdateRequest(BaseModel):
    """Request payload for partially updating a customer operational record."""

    record_type: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=256)
    amount: float | None = None
    status: str | None = Field(default=None, min_length=1, max_length=64)
    eta: str | None = Field(default=None, max_length=128)
    payment_status: str | None = Field(default=None, max_length=128)
    metadata: dict[str, Any] | None = None

    @field_validator("record_type", "title", "status")
    @classmethod
    def _validate_non_empty_if_present(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_str(value)

    @field_validator("eta", "payment_status")
    @classmethod
    def _strip_optional_if_present(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("amount")
    @classmethod
    def _validate_finite_amount(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("amount must be a finite number")
        return float(value) if value is not None else None


class CustomerCreateRequest(BaseModel):
    """Request payload for POST /api/v1/customers."""

    customer_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=200)
    industry: str = Field(min_length=1, max_length=64)
    tier: str = Field(min_length=1, max_length=100)
    preferred_language: str = Field(default="en", min_length=2, max_length=16)
    lifetime_value: float = 0.0
    previous_interactions: list[str] = Field(default_factory=list)
    records: list[CustomerRecordCreateRequest] = Field(default_factory=list)

    @field_validator("customer_id", "name", "industry", "tier", "preferred_language")
    @classmethod
    def _validate_required_strings(cls, value: str) -> str:
        return _strip_required_str(value)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return _strip_required_str(value, min_len=3)

    @field_validator("lifetime_value")
    @classmethod
    def _validate_lifetime_value(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0:
            raise ValueError("lifetime_value must be a finite non-negative number")
        return float(value)


class CustomerUpdateRequest(BaseModel):
    """Request payload for PATCH /api/v1/customers/{customer_id}."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    email: str | None = Field(default=None, min_length=3, max_length=200)
    industry: str | None = Field(default=None, min_length=1, max_length=64)
    tier: str | None = Field(default=None, min_length=1, max_length=100)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=16)
    lifetime_value: float | None = None
    previous_interactions: list[str] | None = None

    @field_validator("name", "industry", "tier", "preferred_language")
    @classmethod
    def _validate_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_str(value)

    @field_validator("email")
    @classmethod
    def _validate_optional_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_str(value, min_len=3)

    @field_validator("lifetime_value")
    @classmethod
    def _validate_lifetime_value(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError("lifetime_value must be a finite non-negative number")
        return float(value) if value is not None else None


class CustomerDeleteResponse(BaseModel):
    """Response payload for DELETE /api/v1/customers/{customer_id}."""

    deleted: bool
    customer_id: str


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
