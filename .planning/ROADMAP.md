# Roadmap — Milestone 1: API-Base Transformation

## Phase 1: FastAPI Foundation, Versioned Routers & Contracts
**Goal:** Replace the Flask HTTP layer with a modular FastAPI application under `/api/v1`, typed with Pydantic v2 schemas, standardized error envelopes, request IDs, CORS, and automatic OpenAPI docs.
- **Requirements:** `API-01`, `API-02`, `API-03`, `API-04`, `API-05`
- **Key Deliverables:**
  - `api/` package (`app.py`, `schemas/`, `routers/`, `middleware.py`, `errors.py`)
  - Updated `requirements.txt` (`fastapi`, `uvicorn[standard]`, `httpx`) and `config.py`
  - All existing endpoints ported to `/api/v1/*` with pagination and OpenAPI documentation
  - Distinct domain exceptions (`EntityNotFoundError`, `DomainValidationError`, `AuthorizationError`)

## Phase 2: API Key Auth, RBAC Scopes & Security Hardening
**Goal:** Secure every endpoint with API key authentication and `customer` / `agent` / `admin` scopes, and resolve all high-severity security and PII bugs.
- **Requirements:** `SEC-01`, `SEC-02`, `SEC-03`, `SEC-04`, `SEC-05`, `SEC-06`
- **Key Deliverables:**
  - `api_keys` SQLite table, key hashing, bootstrap seeding, and `/api/v1/keys` admin endpoints
  - FastAPI auth/scope dependencies (`require_scope(...)`) and tenant/customer ownership guards
  - Fixed conversation IDOR in `ChatbotOrchestrator` & `/api/v1/chat`
  - Full PII redaction across confidence scoring, workflows, agent replies, and survey comments
  - Rate limiting middleware + gated demo reset endpoint

## Phase 3: Database Hardening, CRUD APIs & Domain Integrity
**Goal:** Eliminate hardcoded startup-only data flows by exposing full Customer, Record, Knowledge Base, Workflow, and Settings CRUD APIs backed by hardened SQLite transactions.
- **Requirements:** `DATA-01`, `DATA-02`, `DATA-03`, `DATA-04`, `DATA-05`
- **Key Deliverables:**
  - SQLite WAL mode, `busy_timeout`, indexes, and unit-of-work transaction wrapper
  - `/api/v1/customers` + `/api/v1/customers/{id}/records` CRUD
  - `/api/v1/kb/docs` + `/api/v1/workflows` CRUD with live `KnowledgeRetriever` reload
  - `system_settings` DB table for persistent `confidence_threshold` and config
  - Survey uniqueness constraint, handoff state machine validation, workflow idempotency & record matching, localized escalation replies

## Phase 4: Async SSE Streaming, Background Retraining & Webhooks
**Goal:** Make real-time streaming, model retraining, and external event notifications production-friendly for API consumers.
- **Requirements:** `RT-01`, `RT-02`, `RT-03`
- **Key Deliverables:**
  - Async-safe `EventBus` + scoped `GET /api/v1/stream` SSE endpoint
  - Non-blocking `POST /api/v1/model/retrain` returning `202` + `/api/v1/jobs/{job_id}` polling
  - Outbound HMAC-signed webhook subscriptions (`/api/v1/webhooks`)

## Phase 5: Optional UI Consumer Update & Comprehensive API Test Suite
**Goal:** Point the optional web dashboard cleanly at `/api/v1`, fix frontend XSS vectors, and achieve comprehensive automated API & domain test coverage.
- **Requirements:** `UI-01`, `UI-02`, `TEST-01`
- **Key Deliverables:**
  - `SERVE_WEB_UI` toggle in `config.py` / `api/app.py`
  - Updated `static/app.js` using `/api/v1`, API key support, and safe `data-*` event delegation
  - Expanded test suite (`tests/`) covering all endpoints, auth/RBAC, IDOR, validation, CRUD, jobs, webhooks, and existing ML/workflow flows
