# Requirements — Milestone v1.1: Production Scaling, Containerization & Observability

## 1. Packaging, Containerization & CI (`DEPLOY-*`)

- **DEPLOY-01**: Split runtime vs offline training dependencies (`requirements.txt` slimmed for API inference without `torch`/`pandas` bloat; `requirements-train.txt` for `training/train_models.py`) and generate pinned dependency lockfiles.
- **DEPLOY-02**: Add a production-ready multi-stage `Dockerfile`, `.dockerignore`, and `docker-compose.yml` (FastAPI/Uvicorn API service with `/api/v1/health` healthcheck, PostgreSQL, and Redis profiles).
- **DEPLOY-03**: Add a GitHub Actions CI workflow (`.github/workflows/ci.yml`) running `python -m unittest discover -s tests -v`, `node --check static/app.js`, and Docker build/syntax checks on push and pull requests.

## 2. PostgreSQL Backend & Schema Parity (`DB-*`)

- **DB-01**: Abstract database access behind a backend-neutral repository interface supporting `DATABASE_URL` (`sqlite:///...` default or `postgresql://...` via `psycopg` + connection pool) without breaking existing `SupportDatabase(db_path)` test signatures.
- **DB-02**: Implement PostgreSQL schema initialization/migrations and re-entrant `transaction()` unit-of-work semantics (`SAVEPOINT` + `UNIQUE` constraints + indexes) with full behavioral parity across all CRUD, auth, job, and webhook methods.
- **DB-03**: Add a clean database readiness check (`GET /api/v1/health` or `GET /api/v1/health/ready`) verifying active DB (and optional Redis) connectivity without leaking credentials.

## 3. Multi-Worker Scaling via Redis (`SCALE-*`)

- **SCALE-01**: Upgrade `EventBus` to support a `REDIS_URL` Pub/Sub backend fanning out SSE events (`chat_message`, `handoff_updated`, `proactive_alert`, `threshold_updated`, `model_retrained`, `demo_reset`) across multiple Uvicorn/Gunicorn worker processes, falling back cleanly to the in-memory `EventBus` when `REDIS_URL` is unset.
- **SCALE-02**: Upgrade rate limiting (`api/rate_limit.py`) to support atomic Redis-backed sliding/fixed-window counters when `REDIS_URL` is configured, preserving per-app `InMemoryRateLimiter` fallback for local dev/tests.
- **SCALE-03**: Synchronize runtime settings (`confidence_threshold`) and `IntentClassifier` reload notifications across workers on `model_retrained` / `threshold_updated` events so multi-worker deployments do not serve stale thresholds or pipelines.

## 4. Observability, Audit Logs & Provider Boundaries (`OBS-*`, `PROV-*`)

- **OBS-01**: Add a Prometheus-compatible `GET /api/v1/metrics` endpoint (gated or configurable via `METRICS_ENABLED` / `admin` or internal scrape token) tracking HTTP request counts/latencies by route & status, chat escalations, retrain jobs, and webhook delivery outcomes.
- **OBS-02**: Add optional OpenTelemetry instrumentation (`OTEL_EXPORTER_OTLP_ENDPOINT`) tracing FastAPI requests, DB queries, and outbound `httpx` webhook deliveries without overhead when disabled.
- **OBS-03**: Persist immutable security & admin audit events (`audit_logs` table + `GET /api/v1/audit-logs` paginated `admin` endpoint) recording key creation/revocation, settings mutations, KB/workflow edits, demo resets, and handoff resolutions with `request_id` and `actor_key_id`.
- **PROV-01**: Extract pluggable `WorkflowProvider` interfaces (`EcommerceProvider`, `TelecomProvider`, `BankingProvider`) with default local SQLite-backed demo implementations so external courier, payment, and telecom APIs can be wired into `WorkflowEngine` via dependency injection without modifying core orchestration logic.
