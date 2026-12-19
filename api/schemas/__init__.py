"""Pydantic v2 schema definitions and forward-reference resolution for the FastAPI layer."""

from __future__ import annotations

from api.schemas.analytics import (
    AnalyticsResponse,
    AnalyticsSummarySchema,
    KBDocCreateRequest,
    KBDocDeleteResponse,
    KBDocSchema,
    KBDocUpdateRequest,
    WorkflowCreateRequest,
    WorkflowDeleteResponse,
    WorkflowSchema,
    WorkflowUpdateRequest,
)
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
    CustomerCreateRequest,
    CustomerDeleteResponse,
    CustomerRecordCreateRequest,
    CustomerRecordSchema,
    CustomerRecordUpdateRequest,
    CustomerSchema,
    CustomerUpdateRequest,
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
from api.schemas.jobs import JobResponse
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
from api.schemas.webhooks import (
    WebhookCreateRequest,
    WebhookCreateResponse,
    WebhookDeleteResponse,
    WebhookDeliverySchema,
    WebhookSummarySchema,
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
    "CustomerCreateRequest",
    "CustomerDeleteResponse",
    "CustomerRecordCreateRequest",
    "CustomerRecordSchema",
    "CustomerRecordUpdateRequest",
    "CustomerSchema",
    "CustomerUpdateRequest",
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
    "JobResponse",
    "KBDocCreateRequest",
    "KBDocDeleteResponse",
    "KBDocSchema",
    "KBDocUpdateRequest",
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
    "WebhookCreateRequest",
    "WebhookCreateResponse",
    "WebhookDeleteResponse",
    "WebhookDeliverySchema",
    "WebhookSummarySchema",
    "WorkflowCreateRequest",
    "WorkflowDeleteResponse",
    "WorkflowResultSchema",
    "WorkflowSchema",
    "WorkflowUpdateRequest",
]
