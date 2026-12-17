# Requirements — Milestone 1: API-Base Architecture

## 1. FastAPI Core, Versioning & Contract (`API-*`)

- **API-01**: Replace the Flask entrypoint with a FastAPI application factory (`create_app()`) served via Uvicorn (`app.py` / `api/`), mounted under `/api/v1` routers.
- **API-02**: Define Pydantic v2 request and response schemas for every endpoint so OpenAPI 3.1 (`/docs`, `/redoc`, `/openapi.json`) accurately documents all payloads, query parameters, and response models.
- **API-03**: Enforce a uniform JSON error envelope across all HTTP 4xx/5xx responses (`{"error": {"code": str, "message": str, "details": Any | None, "request_id": str}}`), including validation errors (422) and unhandled exceptions (500).
- **API-04**: Add request correlation middleware injecting/echoing `X-Request-ID`, structured JSON request logging, configurable CORS (`CORS_ORIGINS`), and payload size limits.
- **API-05**: Add `limit`/`offset` pagination metadata (`items`, `total`, `limit`, `offset`) to all collection endpoints (`GET /api/v1/customers`, `/api/v1/handoffs`, `/api/v1/proactive/alerts`, `/api/v1/kb/docs`, etc.).

## 2. Authentication, RBAC & Security Hardening (`SEC-*`)

- **SEC-01**: Implement API Key authentication (`X-API-Key` header or `Authorization: Bearer <key>`) stored hashed in SQLite (`api_keys` table) with bootstrap admin/demo key seeding via env/CLI.
- **SEC-02**: Enforce Role-Based Access Control scopes across endpoints:
  - `customer`: `/api/v1/chat`, own `/api/v1/customers/{id}`, own `/api/v1/conversations/{id}`, `/api/v1/surveys`, customer-scoped SSE/alerts.
  - `agent`: `customer` read scopes + `/api/v1/handoffs/*`, `/api/v1/proactive/*`, `/api/v1/kb/*` read.
  - `admin`: full access including `/api/v1/settings/*`, `/api/v1/model/retrain`, `/api/v1/kb/*` write, `/api/v1/keys/*`, `/api/v1/demo/reset`, `/api/v1/analytics`.
- **SEC-03**: Fix cross-customer conversation IDOR in `/api/v1/chat` and `/api/v1/conversations/{id}` by validating `conversation.customer_id == customer_id` and checking caller ownership/tenant scope.
- **SEC-04**: Apply `mask_pii()` consistently before `ResolutionConfidenceScorer`, `WorkflowEngine`, `HandoffService.send_agent_reply`, and `SurveyFeedbackService.submit_survey` persistence.
- **SEC-05**: Enforce per-key / per-IP rate limiting (especially on `/api/v1/chat` and `/api/v1/model/retrain`) and restrict `POST /api/v1/demo/reset` behind `ENABLE_DEMO_ENDPOINTS` + `admin` scope.
- **SEC-06**: Fix `static/app.js` inline `onclick` XSS attribute injection by switching to `data-*` event delegation.

## 3. Data Integrity, CRUD APIs & Persistence (`DATA-*`)

- **DATA-01**: Harden SQLite in `db/database.py` with `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, secondary indexes on foreign keys/status columns, and atomic transaction support for multi-step orchestration.
- **DATA-02**: Add full CRUD endpoints for Customers (`POST/GET/PATCH/DELETE /api/v1/customers`) and Customer Records (`POST/GET/PATCH /api/v1/customers/{id}/records`).
- **DATA-03**: Move `PRODUCT_DOCS` and `RESOLUTION_WORKFLOWS` into SQLite-backed repositories with `GET/POST/PUT/DELETE /api/v1/kb/docs` and `/api/v1/workflows`, triggering `KnowledgeRetriever` index refresh on mutation.
- **DATA-04**: Persist runtime settings (`confidence_threshold`, etc.) in a `system_settings` DB table so changes via `PATCH /api/v1/settings` survive restarts.
- **DATA-05**: Fix integrity bugs: enforce `UNIQUE(conversation_id)` on `surveys`, validate handoff state transitions (prevent reopening `resolved` handoffs on claim/reply), add workflow record-ID matching & idempotency keys, and localize escalated follow-up messages.

## 4. Real-Time Streaming, Async Jobs & Webhooks (`RT-*`)

- **RT-01**: Upgrade `EventBus` and `GET /api/v1/stream` to async-compatible FastAPI `StreamingResponse` SSE with role/customer filtering and clean client disconnect handling.
- **RT-02**: Offload `POST /api/v1/model/retrain` to a background task/job tracker returning `202 Accepted` with a `GET /api/v1/jobs/{job_id}` status endpoint and thread-safe model swap.
- **RT-03**: Add outbound webhook subscription management (`POST/GET/DELETE /api/v1/webhooks`) with HMAC-SHA256 signatures for `handoff.escalated`, `handoff.resolved`, `proactive.alert_created`, and `survey.submitted` events.

## 5. Decoupled UI Consumer & Verification (`UI-*`, `TEST-*`)

- **UI-01**: Make serving the optional dashboard (`/` and `/static`) configurable via `SERVE_WEB_UI=true|false` (default `true` for local demo, `false` for pure headless deployments).
- **UI-02**: Update `static/app.js` and `templates/index.html` to consume `/api/v1/*`, pass an API key input/header, and respect the standardized error envelope.
- **TEST-01**: Migrate and expand `tests/` to FastAPI `TestClient` (or `httpx`) covering all existing 9 flows plus auth/RBAC, IDOR rejection, Pydantic 422 validation, error envelope format, CRUD endpoints, webhook dispatch, and async retraining jobs.
