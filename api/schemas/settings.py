"""Pydantic v2 schemas for runtime threshold tuning and demo data resets."""

from __future__ import annotations

import math

from pydantic import BaseModel, field_validator

from api.schemas.customers import CustomerSchema


class ThresholdUpdateRequest(BaseModel):
    """Request payload for POST /api/v1/settings/threshold."""

    confidence_threshold: float | None = None

    @field_validator("confidence_threshold")
    @classmethod
    def _validate_finite_threshold(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("confidence_threshold must be a finite number")
        return value


class ThresholdUpdateResponse(BaseModel):
    """Response payload for POST /api/v1/settings/threshold."""

    confidence_threshold: float


class DemoResetResponse(BaseModel):
    """Response payload for POST /api/v1/demo/reset."""

    status: str
    customers: list[CustomerSchema]


class SettingsResponse(BaseModel):
    """Response payload for GET and PATCH /api/v1/settings."""

    confidence_threshold: float
    enable_demo_endpoints: bool
    use_external_llm: bool
    fine_tuned_model_id: str
    currency_code: str
    currency_symbol: str
    updated_at: str | None = None


class SettingsUpdateRequest(BaseModel):
    """Request payload for PATCH /api/v1/settings."""

    confidence_threshold: float | None = None

    @field_validator("confidence_threshold")
    @classmethod
    def _validate_finite_threshold(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("confidence_threshold must be a finite number")
        return value
