"""Pydantic v2 schema definitions and forward-reference resolution for the FastAPI layer."""

from __future__ import annotations

from api.schemas.analytics import AnalyticsResponse, AnalyticsSummarySchema, KBDocSchema
from api.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConfidenceAssessmentSchema,
    IntentCandidateSchema,
    IntentResultSchema,
    RagDocSchema,
    SentimentResultSchema,
    WorkflowResultSchema,
)
from api.schemas.common import ErrorDetail, ErrorEnvelope, PaginatedResponse, PaginationParams
from api.schemas.customers import (
    ConversationContextResponse,
    ConversationDetailSchema,
    ConversationSummarySchema,
    CustomerContextResponse,
    CustomerRecordSchema,
    CustomerSchema,
    MessageSchema,
    SentimentTrajectorySchema,
)
from api.schemas.handoffs import (
    HandoffClaimRequest,
    HandoffReplyRequest,
    HandoffResponse,
    HandoffSchema,
    TranscriptEntrySchema,
)
from api.schemas.health import HealthResponse, ModelStatsSchema
from api.schemas.keys import (
    APIKeyCreateRequest,
    APIKeyCreateResponse,
    APIKeyRevokeResponse,
    APIKeySummarySchema,
)
from api.schemas.proactive import ProactiveAlertSchema, ProactiveScanRequest, ProactiveScanResponse
from api.schemas.settings import DemoResetResponse, ThresholdUpdateRequest, ThresholdUpdateResponse
from api.schemas.surveys import (
    FeedbackRecordSchema,
    RetrainResponse,
    SurveyRequest,
    SurveyResponse,
    SurveySchema,
)

CustomerContextResponse.model_rebuild(
    _types_namespace={"ProactiveAlertSchema": ProactiveAlertSchema}
)
ConversationContextResponse.model_rebuild(
    _types_namespace={"HandoffSchema": HandoffSchema}
)

__all__ = [
    "APIKeyCreateRequest",
    "APIKeyCreateResponse",
    "APIKeyRevokeResponse",
    "APIKeySummarySchema",
    "AnalyticsResponse",
    "AnalyticsSummarySchema",
    "ChatRequest",
    "ChatResponse",
    "ConfidenceAssessmentSchema",
    "ConversationContextResponse",
    "ConversationDetailSchema",
    "ConversationSummarySchema",
    "CustomerContextResponse",
    "CustomerRecordSchema",
    "CustomerSchema",
    "DemoResetResponse",
    "ErrorDetail",
    "ErrorEnvelope",
    "FeedbackRecordSchema",
    "HandoffClaimRequest",
    "HandoffReplyRequest",
    "HandoffResponse",
    "HandoffSchema",
    "HealthResponse",
    "IntentCandidateSchema",
    "IntentResultSchema",
    "KBDocSchema",
    "MessageSchema",
    "ModelStatsSchema",
    "PaginatedResponse",
    "PaginationParams",
    "ProactiveAlertSchema",
    "ProactiveScanRequest",
    "ProactiveScanResponse",
    "RagDocSchema",
    "RetrainResponse",
    "SentimentResultSchema",
    "SentimentTrajectorySchema",
    "SurveyRequest",
    "SurveyResponse",
    "SurveySchema",
    "ThresholdUpdateRequest",
    "ThresholdUpdateResponse",
    "TranscriptEntrySchema",
    "WorkflowResultSchema",
]
