"""Pydantic v2 schemas for outbound webhook subscriptions and delivery logs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

WebhookEventType = Literal[
    "handoff.escalated",
    "handoff.resolved",
    "proactive.alert_created",
    "survey.submitted",
]


class WebhookCreateRequest(BaseModel):
    """Payload for registering an outbound webhook subscription."""

    url: str = Field(min_length=1, max_length=2048)
    events: list[WebhookEventType] = Field(min_length=1)
    description: str = Field(default="", max_length=255)

    @field_validator("url")
    @classmethod
    def validate_non_blank_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Webhook URL must not be blank")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("events")
    @classmethod
    def deduplicate_events(cls, value: list[WebhookEventType]) -> list[WebhookEventType]:
        return list(dict.fromkeys(value))


class WebhookSummarySchema(BaseModel):
    """Public metadata view for an outbound webhook subscription without secret."""

    webhook_id: str
    url: str
    events: list[str]
    description: str
    is_active: bool
    created_by_key_id: str | None = None
    created_at: str
    updated_at: str


class WebhookCreateResponse(WebhookSummarySchema):
    """One-time webhook creation response containing the plaintext signing secret."""

    secret: str


class WebhookDeleteResponse(BaseModel):
    """Response confirming deletion of an outbound webhook subscription."""

    deleted: bool
    webhook_id: str


class WebhookDeliverySchema(BaseModel):
    """Auditable delivery attempt record for an outbound webhook event."""

    delivery_id: str
    webhook_id: str
    event_type: str
    payload: dict[str, Any]
    status: Literal["succeeded", "failed"]
    http_status: int | None = None
    attempts: int
    error_message: str = ""
    delivered_at: str
