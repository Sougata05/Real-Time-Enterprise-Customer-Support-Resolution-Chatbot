# ResolveAI — API-First Enterprise Customer Support Platform

## Vision

Transform **ResolveAI** into a horizontally scalable, container-ready, observable enterprise API platform while keeping zero-config SQLite + in-memory single-node operation seamless for local development and automated testing.

## Current State (Shipped v1.0 — 2026-12-19)

- **HTTP & OpenAPI Layer (`api/`, `app.py`):** Modular FastAPI ASGI app (`uvicorn app:application`) mounted under `/api/v1/*` with Pydantic v2 schemas, `/docs` & `/redoc`, uniform `ErrorEnvelope`, pure ASGI `RequestContextMiddleware` (`X-Request-ID`, JSON logs) & `PayloadLimitMiddleware` (`413`), CORS, and `PaginatedResponse[T]`.
- **Security & RBAC (`api/security.py`, `api/rate_limit.py`, `ml/pii_guard.py`):** SHA-256 / HMAC-SHA256 `api_keys` (`X-API-Key` + `Authorization: Bearer`), `customer`/`agent`/`admin` scopes, conversation ownership/IDOR blocking, consistent `mask_pii()` across scoring/workflows/replies/surveys, per-app sliding-window rate limiting (`429`), `ENABLE_DEMO_ENDPOINTS` gating, and DOM XSS delegation.
- **Database & Repositories (`db/database.py`, `ml/rag_engine.py`, `ml/confidence.py`):** Hardened SQLite WAL (`busy_timeout=5000`, 17 indexes, re-entrant `BEGIN IMMEDIATE` / `SAVEPOINT` `transaction()`), CRUD APIs for Customers, Records, KB Docs (live `KnowledgeRetriever.reload()`), Workflows, and persisted `system_settings`, plus survey/handoff `409` guards, boundary record-ID matching, `workflow_executions` idempotency, and 7-language escalation replies.
- **Real-Time & Integrations (`services/event_bus.py`, `services/job_service.py`, `services/webhook_service.py`):** Async `StreamingResponse` SSE (`GET /api/v1/stream`) with customer filtering and clean disconnect cleanup, `202 Accepted` background retraining (`POST /api/v1/model/retrain`, `GET /api/v1/jobs/{job_id}`) with thread-safe `RLock` + `os.replace` model swaps, and SSRF-safe HMAC-SHA256 outbound webhooks (`/api/v1/webhooks*`).
- **Optional UI & Test Suite (`templates/index.html`, `static/app.js`, `tests/`):** `SERVE_WEB_UI=true|false` toggle, API key header & `ReadableStream` SSE consumer UI, and `57/57` passing `unittest` tests (`node --check static/app.js` exit 0).

## Active Milestone: v1.1 — Production Scaling, Containerization & Observability

### Goals
1. **Containerization & CI/CD:** Separate runtime vs training dependencies with pinned lockfiles, multi-stage `Dockerfile` + `docker-compose.yml` (API, Postgres, Redis), and GitHub Actions CI running `unittest` + JS checks.
2. **PostgreSQL Backend Support:** Support `DATABASE_URL` (`postgresql://...`) alongside default SQLite via a unified repository/transaction abstraction with schema migrations and full CRUD/integrity parity.
3. **Multi-Worker Scaling via Redis:** Support `REDIS_URL` for cross-worker `EventBus` Pub/Sub SSE delivery, distributed rate limiting, and model-retrain reload notifications while keeping in-memory fallbacks when unset.
4. **Observability & Provider Boundaries:** Expose Prometheus `/api/v1/metrics`, optional OpenTelemetry tracing, structured admin/security audit logs, and pluggable `WorkflowEngine` provider adapter interfaces.

### Out of Scope (v1.1)
- Kubernetes Helm charts / Terraform cloud-specific IaC.
- Live third-party courier/payment/telecom credentials (v1.1 defines tested adapter interfaces and mock/HTTP provider boundaries).
- React/Next.js frontend rewrite.

<details>
<summary>Archived v1.0 Baseline Decisions & Context</summary>

- **Core ML & Domain Engine:** `IntentClassifier` (`ml/intent_model.py`), `KnowledgeRetriever` (`ml/rag_engine.py`), `mask_pii` (`ml/pii_guard.py`), 7-language detection/localization (`ml/language.py`), `sentiment.py`, `confidence.py`, `llm_adapter.py`, `services/*`, and `SupportDatabase` (`db/database.py`).
- **Locked v1.0 Architecture:** FastAPI + Uvicorn ASGI; Headless API + optional UI consumer (`SERVE_WEB_UI`); API Key + RBAC scopes (`customer`, `agent`, `admin`); versioned `/api/v1` + uniform `ErrorEnvelope` + `PaginatedResponse[T]`.
- **v1.0 Archive:** `.planning/milestones/v1.0-ROADMAP.md` & `.planning/milestones/v1.0-REQUIREMENTS.md`.

</details>
