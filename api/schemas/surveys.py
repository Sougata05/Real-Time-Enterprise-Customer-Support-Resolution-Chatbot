"""Pydantic v2 schemas for CSAT surveys, feedback capture, and model retraining."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from api.schemas.health import ModelStatsSchema


class SurveyRequest(BaseModel):
    """Request payload for POST /api/v1/surveys."""

    conversation_id: str = Field(min_length=1)
    csat_score: int = 5
    resolved_confirmed: bool = True
    comment: str = ""
    corrected_intent: str | None = None

    @field_validator("conversation_id")
    @classmethod
    def _validate_conversation_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("conversation_id must not be blank")
        return stripped

    @field_validator("comment")
    @classmethod
    def _strip_comment(cls, value: str) -> str:
        return value.strip()


class SurveySchema(BaseModel):
    """Stored CSAT survey record."""

    survey_id: str
    conversation_id: str
    customer_id: str
    csat_score: int
    resolved_confirmed: bool
    comment: str
    created_at: str


class FeedbackRecordSchema(BaseModel):
    """Closed-loop labeled feedback record used for intent model retraining."""

    feedback_id: str
    conversation_id: str
    user_text: str
    predicted_intent: str
    corrected_intent: str
    csat_score: int
    used_in_training: bool
    created_at: str


class SurveyResponse(BaseModel):
    """Response payload for POST /api/v1/surveys."""

    survey: SurveySchema
    feedback_recorded: FeedbackRecordSchema | None = None


class RetrainResponse(BaseModel):
    """Response payload for POST /api/v1/model/retrain."""

    newly_incorporated: int
    model_stats: ModelStatsSchema
