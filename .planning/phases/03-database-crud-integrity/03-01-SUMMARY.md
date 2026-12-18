---
phase: 03-database-crud-integrity
plan: 01
status: complete
subsystem: database-and-settings
tags: [sqlite, wal, transactions, indexes, conflict-handling, settings, rbac]
requires:
  - 02-auth-rbac-security
provides:
  - SQLite WAL mode, per-connection PRAGMAs (busy_timeout=5000, synchronous=NORMAL, foreign_keys=ON), and 17 secondary/unique indexes
  - Re-entrant threading.local() BEGIN IMMEDIATE / SAVEPOINT unit-of-work transaction() and executescript()-free reset_demo_data()
  - DatabaseConflictError and HTTP 409 CONFLICT ErrorEnvelope mapping (DomainConflictError + global handler)
  - system_settings, kb_docs, workflows, and workflow_executions schemas with independent seeding and helper repositories
  - GET /api/v1/settings, PATCH /api/v1/settings, persisted POST /api/v1/settings/threshold, and startup threshold sync
affects:
  - 03-02-PLAN
  - 03-03-PLAN
tech-stack:
  added: []
  patterns: [threading.local() re-entrant BEGIN IMMEDIATE / SAVEPOINT transactions, SQLite WAL + busy_timeout=5000, JSON-backed system_settings upsert, independent table seeding]
key-files:
  created: []
  modified:
    - db/database.py
    - api/errors.py
    - api/security.py
    - api/schemas/settings.py
    - api/routers/settings.py
    - api/routers/__init__.py
    - api/app.py
    - tests/test_security.py
decisions:
  - "Preserved explicit confidence_threshold overrides passed to create_app(...) while seeding system_settings when empty and restoring persisted thresholds when confidence_threshold is None."
  - "Added get_setting_record() on SupportDatabase alongside get_setting(), set_setting(), and list_settings() so GET /api/v1/settings surfaces updated_at cleanly."
  - "Kept api_keys and system_settings preserved across reset_demo_data() while re-seeding customers, kb_docs, and workflows inside a single transaction()."
actuals:
  tokens: 8937
  tasks: 3
  commits: 0
  plan_head_before: 3a3418f8a0bd0dd33b8c7d956a8d30934699ec93
  plan_head_after: 3a3418f8a0bd0dd33b8c7d956a8d30934699ec93
metrics:
  completed_date: 2026-12-18
---

# Phase 3 Plan 01: SQLite Hardening, Schema Foundation & Persisted Settings Summary

**Plan:** `03-01-PLAN.md` (Wave 1)
**Status:** Complete (`TRACER_SETTINGS_WAL_OK`, `TX_INDEX_OK`, `ALL_WAVE1_INVARIANTS_OK`, `26/26` `unittest` cases passing)
**One-liner:** Hardened `SupportDatabase` with WAL mode, per-connection PRAGMAs, re-entrant `BEGIN IMMEDIATE`/`SAVEPOINT` transactions, 17 secondary/unique indexes, `409 CONFLICT` mapping, `system_settings`/`kb_docs`/`workflows`/`workflow_executions` tables with independent seeding, and restart-surviving `GET/PATCH /api/v1/settings`.

## Delivered Artifacts

### SQLite Hardening & Transactions (`db/database.py`)
- `db/database.py` — Added `DatabaseConflictError`, `threading.local()` transaction state (`self._tx_local`), `_open_connection()` setting `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 5000`, and `PRAGMA synchronous = NORMAL` on every connection, and rollback-on-exception inside `connect()` (reusing active transaction connections without premature commit/close).
- `db/database.py` — Implemented `@contextmanager def transaction()` acquiring `BEGIN IMMEDIATE` at depth 0 and `SAVEPOINT sp_{depth}` / `RELEASE SAVEPOINT` / `ROLLBACK TO SAVEPOINT` for nested blocks.
- `db/database.py` — Replaced `executescript()` in `_init_schema()` and `reset_demo_data()` with sequential `conn.execute(...)` calls, enabled `PRAGMA journal_mode = WAL`, deduplicated legacy `surveys` rows (`MIN(rowid)` per `conversation_id`), and created all 17 secondary/unique indexes (including `idx_surveys_conversation_unique`, `idx_kb_docs_industry`, `idx_kb_docs_intent`, and `idx_workflow_exec_lookup`).
- `db/database.py` — Wrapped `save_survey()` `sqlite3.IntegrityError` into `DatabaseConflictError`.

### `system_settings`, `kb_docs`, `workflows`, and `workflow_executions` (`db/database.py`)
- `db/database.py` — Added `system_settings`, `kb_docs`, `workflows`, and `workflow_executions` tables to `_init_schema()`.
- `db/database.py` — Added `_insert_seed_kb_docs()` and `_insert_seed_workflows()`, updated `seed_if_empty()` to check and seed `customers`, `kb_docs`, and `workflows` counts independently inside `transaction()`, and updated `reset_demo_data()` to clear and re-seed `kb_docs`, `workflows`, and `workflow_executions` while preserving `api_keys` and `system_settings`.
- `db/database.py` — Added `get_setting`, `get_setting_record`, `set_setting`, `list_settings`, `list_kb_docs`, `_hydrate_workflow`, `list_workflows`, `get_workflow`, `get_workflows_map`, `get_workflow_execution`, and `record_workflow_execution`.

### Conflict Handling, Scopes & Persisted Settings API (`api/errors.py`, `api/security.py`, `api/schemas/settings.py`, `api/routers/settings.py`, `api/routers/__init__.py`, `api/app.py`, `tests/test_security.py`)
- `api/errors.py` & `api/routers/__init__.py` — Added `409: "CONFLICT"` to `_HTTP_STATUS_CODES`, `DomainConflictError`, global `@app.exception_handler(DatabaseConflictError)` returning `409 CONFLICT` `ErrorEnvelope`, and `409` OpenAPI response on `v1_router`.
- `api/security.py` — Added `"customers:write"` and `"settings:read"` to `ROLE_SCOPES["admin"]`.
- `api/schemas/settings.py` & `api/routers/settings.py` — Added `SettingsResponse` and `SettingsUpdateRequest` (finite float validator), implemented `GET /api/v1/settings` (`settings:read`) and `PATCH /api/v1/settings` (`settings:write`), and updated `POST /api/v1/settings/threshold` to persist clamped (`0.30..0.95`) values into `system_settings` alongside `orchestrator.scorer.threshold` and `event_bus`.
- `api/app.py` — Updated `create_app()` to sync `orchestrator.scorer.threshold` from `system_settings` when `confidence_threshold is None`, or seed `system_settings` when uninitialized.
- `tests/test_security.py` — Updated `test_sec02_full_20_route_rbac_matrix` so `customer`, `agent`, and `admin` each submit `/api/v1/surveys` against distinct `CUST-101` conversation IDs.

## Deviations from Plan

None - plan executed as written. Note: commits were not created directly on `main` per the pre-commit protected-branch safety assertion (`HEAD` is on `main`); all modified files remain in the working tree for orchestrator commit/merge handling, and `static/app.js` was not modified.

## Known Stubs

None.

## Verification

- **Task 1 (`TRACER_SETTINGS_WAL_OK`):** Verified `PATCH /api/v1/settings` (`0.81`) persists across a fresh `create_app(db_path=...)` restart (`confidence_threshold=None`), updates `orchestrator.scorer.threshold`, and configures `PRAGMA journal_mode == wal` and `PRAGMA busy_timeout == 5000`.
- **Task 2 (`TX_INDEX_OK`):** Verified `PRAGMA journal_mode == wal`, `PRAGMA busy_timeout == 5000`, `PRAGMA foreign_keys == 1`, `idx_surveys_conversation_unique` / `idx_messages_conversation`, `DatabaseConflictError` on duplicate `save_survey()`, and `db.transaction()` rollback on exception.
- **Wave 1 Cross-Cutting Invariants (`ALL_WAVE1_INVARIANTS_OK`):** Verified all 17 indexes in `sqlite_master`, nested `SAVEPOINT` + outer `BEGIN IMMEDIATE` rollback, `reset_demo_data()` rollback inside an aborted transaction, preservation of `api_keys` and `system_settings` across `reset_demo_data()`, brownfield duplicate survey deduplication + independent `kb_docs`/`workflows` seeding (`11` each), `record_workflow_execution()` idempotency (`WFEX-*`), and `409 CONFLICT` HTTP `ErrorEnvelope` on duplicate survey POST.
- **Regression Suite:** `python -m unittest tests.test_chatbot tests.test_api_v1 tests.test_security -v` -> `Ran 26 tests in 45.994s` — `OK`.

## Self-Check: PASSED
