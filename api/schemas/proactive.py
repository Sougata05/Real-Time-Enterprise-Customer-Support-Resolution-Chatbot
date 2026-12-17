"""Pydantic v2 schemas for proactive outreach alerts and anomaly scans."""

from __future__ import annotations

from pydantic import BaseModel, field_validator


class ProactiveAlertSchema(BaseModel):
    """Proactive customer outreach alert generated from operational signals."""

    alert_id: str
    customer_id: str
    record_id: str
    issue_type: str
    severity: str
    language: str
    outreach_message: str
    conversation_id: str
    status: str
    created_at: str


class ProactiveScanRequest(BaseModel):
    """Request payload for POST /api/v1/proactive/scan."""

    customer_id: str | None = None

    @field_validator("customer_id")
    @classmethod
    def _strip_optional_customer_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class ProactiveScanResponse(BaseModel):
    """Response payload for POST /api/v1/proactive/scan."""

    new_alerts: list[ProactiveAlertSchema]
    total_alerts: list[ProactiveAlertSchema]
