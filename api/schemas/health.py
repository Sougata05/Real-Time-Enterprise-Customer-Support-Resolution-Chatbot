"""Pydantic v2 schemas for system health and ML model training statistics."""

from __future__ import annotations

from pydantic import BaseModel


class ModelStatsSchema(BaseModel):
    """Training metrics reported by the intent classification pipeline."""

    total_samples: int
    base_historical_samples: int
    feedback_samples_incorporated: int
    num_intents: int
    train_accuracy: float
    cv_accuracy: float


class HealthResponse(BaseModel):
    """Response payload for GET /api/v1/health."""

    status: str
    app_name: str
    confidence_threshold: float
    backend: str
    model_stats: ModelStatsSchema
    industries: dict[str, dict[str, str]]
    supported_languages: list[str]
