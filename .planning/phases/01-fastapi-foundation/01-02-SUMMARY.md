---
phase: 01-fastapi-foundation
plan: 02
status: complete
subsystem: api
tags: [fastapi, pydantic-v2, openapi, sse, pagination]
key-files:
  created:
    - api/schemas/customers.py
    - api/schemas/handoffs.py
    - api/schemas/chat.py
    - api/schemas/proactive.py
    - api/schemas/surveys.py
    - api/schemas/analytics.py
    - api/schemas/settings.py
    - api/routers/chat.py
    - api/routers/customers.py
    - api/routers/handoffs.py
    - api/routers/proactive.py
    - api/routers/surveys.py
    - api/routers/analytics.py
    - api/routers/settings.py
    - api/routers/stream.py
  modified:
    - api/schemas/__init__.py
    - api/routers/__init__.py
---

# Phase 1 Plan 02: Versioned `/api/v1` Schemas & Domain Routers Summary

**Plan:** `01-02-PLAN.md` (Wave 2)
**Status:** Complete (`ALL_V1_ROUTES_OK 17`, `FULL_INTEGRATION_OK`)
**One-liner:** Full `/api/v1/*` domain Pydantic v2 schemas, paginated collection endpoints, typed domain error mapping, and unbuffered SSE streaming across 9 aggregated routers.

## Delivered Artifacts

### Domain Pydantic v2 Schemas (`api/schemas/`)
- `api/schemas/customers.py` — `CustomerRecordSchema`, `CustomerSchema`, `MessageSchema` (drops raw `metadata_json` via Pydantic v2 `extra="ignore"`), `ConversationSummarySchema` (coerces SQLite `0`/`1` `is_proactive`), `ConversationDetailSchema`, `SentimentTrajectorySchema`, `CustomerContextResponse`, and `ConversationContextResponse`.
- `api/schemas/handoffs.py` — `TranscriptEntrySchema`, `HandoffSchema`, `HandoffClaimRequest` (strips whitespace / rejects explicit empty string), `HandoffReplyRequest` (strips & validates non-empty `reply_text`), and `HandoffResponse`.
- `api/schemas/chat.py` — `IntentCandidateSchema`, `IntentResultSchema`, `SentimentResultSchema`, `ConfidenceAssessmentSchema` (with defaults for `escalation_reason` and `breakdown`), `RagDocSchema`, `WorkflowResultSchema`, `ChatRequest`, and `ChatResponse` (with defaults for `rag_docs`, `workflow_result`, and `handoff` to handle both standard and already-escalated turns).
- `api/schemas/proactive.py` — `ProactiveAlertSchema`, `ProactiveScanRequest`, and `ProactiveScanResponse`.
- `api/schemas/surveys.py` — `SurveyRequest`, `SurveySchema`, `FeedbackRecordSchema` (coerces `used_in_training`), `SurveyResponse`, and `RetrainResponse`.
- `api/schemas/analytics.py` — `AnalyticsSummarySchema`, `AnalyticsResponse`, and `KBDocSchema`.
- `api/schemas/settings.py` — `ThresholdUpdateRequest` (`math.isfinite` check rejecting `NaN`/`Inf` with `422`), `ThresholdUpdateResponse`, and `DemoResetResponse`.
- `api/schemas/__init__.py` — Re-exports all schemas and runs `.model_rebuild(_types_namespace=...)` on `CustomerContextResponse` and `ConversationContextResponse`.

### Domain Routers (`api/routers/`)
- `api/routers/customers.py` — `GET /customers` (`PaginatedResponse[CustomerSchema]`), `GET /customers/{customer_id}`, and `GET /conversations/{conversation_id}` raising `EntityNotFoundError` (`404`) when missing.
- `api/routers/chat.py` — `POST /chat` calling `orchestrator.handle_message`, translating `ValueError` to `EntityNotFoundError`, and publishing `chat_message` / `handoff_updated` on `EventBus`.
- `api/routers/handoffs.py` — `GET /handoffs` (`PaginatedResponse[HandoffSchema]` with optional `status` filter), `POST /handoffs/{handoff_id}/claim`, and `POST /handoffs/{handoff_id}/reply`.
- `api/routers/proactive.py` — `GET /proactive/alerts` (`PaginatedResponse[ProactiveAlertSchema]` with optional `customer_id` filter) and `POST /proactive/scan`.
- `api/routers/surveys.py` — `POST /surveys` and `POST /model/retrain`.
- `api/routers/analytics.py` — `GET /analytics` and `GET /kb/docs` (`PaginatedResponse[KBDocSchema]` with optional `industry` filter over `orchestrator.rag.docs` + `RESOLUTION_WORKFLOWS`).
- `api/routers/settings.py` — `POST /settings/threshold` (clamped to `[0.30, 0.95]`) and `POST /demo/reset`.
- `api/routers/stream.py` — `GET /stream` returning `StreamingResponse(event_bus.stream(), media_type="text/event-stream")` with `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
- `api/routers/__init__.py` — Aggregates all 9 routers (`health`, `chat`, `customers`, `handoffs`, `proactive`, `surveys`, `analytics`, `settings`, `stream`) under `v1_router` (`prefix="/api/v1"`).

## Deviations from Plan

None - plan executed as written. Note: commits were not created directly on `main` per the pre-commit protected-branch safety assertion (`HEAD` is on `main`).

## Known Stubs

None.

## Verification

- Task 1 schema verification: `SCHEMAS_OK 16`, `CUSTOMERS_OK`, `HANDOFFS_OK`.
- Task 2 router import verification: `ROUTERS_PART1_OK 1 3 3 2`.
- Task 3 OpenAPI + route + contract verification (with isolated temp SQLite/model dir cleaned up in `finally`):
  - `ALL_V1_ROUTES_OK 17` — All 17 `/api/v1/*` paths present in `/openapi.json`.
  - `FULL_INTEGRATION_OK` — Verified `PaginatedResponse[T]` (`items`, `total`, `limit`, `offset`) on `/customers`, `/handoffs`, `/proactive/alerts`, and `/kb/docs`; standard and already-escalated `POST /api/v1/chat` turns; `metadata_json` exclusion on `/conversations/{id}`; `EntityNotFoundError` (`404`) and `RequestValidationError` (`422`) `ErrorEnvelope` responses; `POST /api/v1/surveys`, `POST /api/v1/model/retrain`, `POST /api/v1/proactive/scan`, `GET /api/v1/analytics`, `POST /api/v1/settings/threshold`, `POST /api/v1/demo/reset`, and `GET /api/v1/stream` SSE handshake.

## Self-Check: PASSED
