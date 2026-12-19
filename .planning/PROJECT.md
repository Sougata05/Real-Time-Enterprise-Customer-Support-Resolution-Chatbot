# ResolveAI — API-First Enterprise Customer Support Platform

## Vision

Transform **ResolveAI** from a monolithic Flask + Jinja2 demo application into a production-ready, **headless API-based platform** powered by **FastAPI**, versioned under `/api/v1`, with native Pydantic schemas, interactive OpenAPI/Swagger documentation, API key + role-based scope security, and database-backed customer/record/knowledge management. The existing web dashboard (`templates/index.html`, `static/app.js`) is preserved strictly as an optional consumer client pointing to `/api/v1`.

## Current State (Shipped v1.0 — 2026-12-19)

- **HTTP & OpenAPI Layer (`api/`, `app.py`):** Modular FastAPI ASGI app (`uvicorn app:application`) mounted under `/api/v1/*` with Pydantic v2 schemas, `/docs` & `/redoc`, uniform `ErrorEnvelope`, pure ASGI `RequestContextMiddleware` (`X-Request-ID`, JSON logs) & `PayloadLimitMiddleware` (`413`), CORS, and `PaginatedResponse[T]`.
- **Security & RBAC (`api/security.py`, `api/rate_limit.py`, `ml/pii_guard.py`):** SHA-256 / HMAC-SHA256 `api_keys` (`X-API-Key` + `Authorization: Bearer`), `customer`/`agent`/`admin` scopes, conversation ownership/IDOR blocking, consistent `mask_pii()` across scoring/workflows/replies/surveys, per-app sliding-window rate limiting (`429`), `ENABLE_DEMO_ENDPOINTS` gating, and DOM XSS delegation.
- **Database & Repositories (`db/database.py`, `ml/rag_engine.py`, `ml/confidence.py`):** Hardened SQLite WAL (`busy_timeout=5000`, 17 indexes, re-entrant `BEGIN IMMEDIATE` / `SAVEPOINT` `transaction()`), CRUD APIs for Customers, Records, KB Docs (live `KnowledgeRetriever.reload()`), Workflows, and persisted `system_settings`, plus survey/handoff `409` guards, boundary record-ID matching, `workflow_executions` idempotency, and 7-language escalation replies.
- **Real-Time & Integrations (`services/event_bus.py`, `services/job_service.py`, `services/webhook_service.py`):** Async `StreamingResponse` SSE (`GET /api/v1/stream`) with customer filtering and clean disconnect cleanup, `202 Accepted` background retraining (`POST /api/v1/model/retrain`, `GET /api/v1/jobs/{job_id}`) with thread-safe `RLock` + `os.replace` model swaps, and SSRF-safe HMAC-SHA256 outbound webhooks (`/api/v1/webhooks*`).
- **Optional UI & Test Suite (`templates/index.html`, `static/app.js`, `tests/`):** `SERVE_WEB_UI=true|false` toggle, API key header & `ReadableStream` SSE consumer UI, and `57/57` passing `unittest` tests (`node --check static/app.js` exit 0).

## Next Milestone Goals

- PostgreSQL + Redis (`EventBus` pub/sub & distributed rate limiting) for multi-worker / horizontal scaling.
- External courier, payment gateway, and telecom provider adapters behind `WorkflowEngine` service interfaces.
- Containerization (`Dockerfile`, CI/CD pipeline, and pinned lockfile).

<details>
<summary>Existing System Context & Milestone v1.0 Baseline Decisions</summary>

- **Core ML & Domain Engine (Reused):** `IntentClassifier` (`ml/intent_model.py`), `KnowledgeRetriever` (`ml/rag_engine.py`), `mask_pii` (`ml/pii_guard.py`), 7-language detection/localization (`ml/language.py`), `sentiment.py`, `confidence.py`, `llm_adapter.py`, `services/*`, and `SupportDatabase` (`db/database.py`).
- **Locked Architectural Decisions for v1.0:** FastAPI + Uvicorn ASGI; Headless API + optional UI consumer (`SERVE_WEB_UI`); API Key + RBAC scopes (`customer`, `agent`, `admin`); versioned `/api/v1` + uniform `ErrorEnvelope` + `PaginatedResponse[T]`.
- **v1.0 Out of Scope:** PostgreSQL/Redis migration, live external provider APIs, React/Next.js frontend rewrite.

</details>
