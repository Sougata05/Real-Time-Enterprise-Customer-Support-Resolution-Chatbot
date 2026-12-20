# Roadmap

## Completed Milestones

- **v1.0 — API-Base Transformation** (Shipped 2026-12-19, Phases 1–5, 15 plans, 57/57 tests passing) — [Archive](milestones/v1.0-ROADMAP.md) · [Requirements](milestones/v1.0-REQUIREMENTS.md)

---

## Active Milestone: v1.1 — Production Scaling, Containerization & Observability

### Phase 6: Dependency Pinning, Containerization & CI Pipeline
**Goal:** Slim and pin runtime vs training dependencies, containerize ResolveAI with `Dockerfile` + `docker-compose.yml`, and automate verification in GitHub Actions CI.
- **Requirements:** `DEPLOY-01`, `DEPLOY-02`, `DEPLOY-03`
- **Key Deliverables:**
  - Slimmed `requirements.txt` + `requirements-train.txt` + pinned lockfiles
  - Multi-stage `Dockerfile`, `.dockerignore`, `docker-compose.yml` (API, Postgres, Redis)
  - `.github/workflows/ci.yml` running `unittest` and `node --check static/app.js`
- **Plans:** 2 plans
  - [x] `06-01-PLAN.md` — Runtime vs training dependency split, pinned lockfiles, `.dockerignore`, multi-stage non-root `Dockerfile`, and `docker-compose.yml` (`DEPLOY-01`, `DEPLOY-02`)
  - [ ] `06-02-PLAN.md` — GitHub Actions CI workflow (`.github/workflows/ci.yml`), `README.md` docs update, and `tests/test_packaging_ci.py` (`DEPLOY-03`)

### Phase 7: PostgreSQL Backend & Database Readiness
**Goal:** Support `DATABASE_URL` (`postgresql://...`) alongside zero-config SQLite with full schema, transaction, and CRUD parity plus readiness probes.
- **Requirements:** `DB-01`, `DB-02`, `DB-03`
- **Key Deliverables:**
  - Backend-neutral repository/pool layer (`DATABASE_URL` selector supporting SQLite and PostgreSQL via `psycopg`)
  - PostgreSQL schema bootstrap/migrations & re-entrant `transaction()` parity
  - `GET /api/v1/health/ready` DB/Redis readiness endpoint

### Phase 8: Multi-Worker Scaling via Redis
**Goal:** Enable multi-worker Uvicorn/Gunicorn deployments with cross-worker SSE Pub/Sub, distributed rate limiting, and worker-wide threshold/model synchronization.
- **Requirements:** `SCALE-01`, `SCALE-02`, `SCALE-03`
- **Key Deliverables:**
  - `REDIS_URL`-backed `EventBus` Pub/Sub with seamless in-memory fallback
  - Distributed Redis rate limiter (`api/rate_limit.py`) with in-memory fallback
  - Cross-worker `confidence_threshold` and `IntentClassifier` reload sync

### Phase 9: Observability, Audit Logging & Provider Boundaries
**Goal:** Add Prometheus metrics, optional OpenTelemetry tracing, immutable admin/security audit logs, and pluggable external provider interfaces for `WorkflowEngine`.
- **Requirements:** `OBS-01`, `OBS-02`, `OBS-03`, `PROV-01`
- **Key Deliverables:**
  - `GET /api/v1/metrics` Prometheus endpoint & optional `OTEL_EXPORTER_OTLP_ENDPOINT` tracing
  - `audit_logs` repository + `GET /api/v1/audit-logs` (`admin`-scoped paginated endpoint)
  - Pluggable `EcommerceProvider`, `TelecomProvider`, and `BankingProvider` interfaces injected into `WorkflowEngine`
