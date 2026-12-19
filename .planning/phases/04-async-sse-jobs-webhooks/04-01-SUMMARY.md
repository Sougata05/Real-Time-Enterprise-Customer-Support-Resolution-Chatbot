---
phase: 04-async-sse-jobs-webhooks
plan: 01
status: complete
subsystem: realtime-sse-and-async-jobs
tags: [sse, asyncio, event-bus, rlock, joblib, sqlite, background-tasks, rbac, jobs]
requires:
  - 03-database-crud-integrity
provides:
  - Dual sync/async EventBus (stream_async() with asyncio.Queue(maxsize=100), loop.call_soon_threadsafe drop-oldest eviction, keepalive, customer_id filtering, and clean disconnect cleanup)
  - Non-blocking async GET /api/v1/stream handler passing request.is_disconnected and customer_id scoping
  - Thread-safe IntentClassifier with _model_lock (RLock), _train_lock (Lock), get_training_stats(), and atomic os.replace() joblib persistence
  - SQLite jobs table, idx_jobs_status_created index, create_job/get_job/list_jobs/update_job repository methods, and reset_demo_data() preservation
  - Admin RBAC scopes jobs:read, webhooks:read, and webhooks:write
  - JobService serialized retrain runner publishing model_retrained/model_retrain_failed SSE events
  - Non-blocking HTTP 202 POST /api/v1/model/retrain (BackgroundTasks + JobResponse) and admin-only GET /api/v1/jobs and GET /api/v1/jobs/{job_id}
affects:
  - 04-02-PLAN
  - 04-03-PLAN
tech-stack:
  added: []
  patterns: [loop.call_soon_threadsafe async SSE fan-out, RLock atomic model pointer swap, temp-file + os.replace() atomic joblib save, FastAPI BackgroundTasks + SQLite job tracking]
key-files:
  created:
    - services/job_service.py
    - api/schemas/jobs.py
    - api/routers/jobs.py
  modified:
    - services/event_bus.py
    - api/routers/stream.py
    - ml/intent_model.py
    - db/database.py
    - api/security.py
    - api/schemas/__init__.py
    - api/routers/surveys.py
    - api/routers/__init__.py
    - api/dependencies.py
    - api/app.py
    - tests/test_chatbot.py
    - tests/test_security.py
decisions:
  - "Extracted IntentClassifier._train_unlocked() so load_or_train() and train() share the non-reentrant _train_lock without self-deadlock while keeping _model_lock as an RLock for fast pointer swaps."
  - "Closed the tempfile.NamedTemporaryFile handle prior to joblib.dump() and os.replace() to avoid Windows file-locking PermissionError during atomic model persistence."
  - "Placed the initial SSE connected frame yield inside stream_async()'s try/finally block so immediate post-connect disconnects still unsubscribe cleanly."
actuals:
  tokens: 7792
  tasks: 3
  commits: 3
  plan_head_before: 6b2ee0a972c9acf93895ff37e8576d53db52fffa
  plan_head_after: a0d4222914d213e00a181d5e4441cf09020eb9e2
metrics:
  completed_date: 2026-12-19
---

# Phase 4 Plan 01: Async SSE Streaming, Thread-Safe Model Swap & 202 Background Retraining Summary

**Plan:** `04-01-PLAN.md` (Wave 1)
**Status:** Complete (`TRACER_SSE_AND_MODEL_LOCK_OK`, `JOB_SERVICE_OK`, `WAVE1_API_INVARIANTS_OK`, `40/40` `unittest` cases passing)
**One-liner:** Upgraded `EventBus` and `GET /api/v1/stream` to non-blocking `asyncio.Queue` SSE with instant disconnect cleanup, hardened `IntentClassifier` with `RLock` pointer swaps and atomic `os.replace()` saves, and offloaded `POST /api/v1/model/retrain` to `202 Accepted` SQLite-backed `BackgroundTasks` jobs inspectable at `GET /api/v1/jobs*`.

## Delivered Artifacts

### Task 1: Async SSE EventBus & Thread-Safe `IntentClassifier` (`services/event_bus.py`, `api/routers/stream.py`, `ml/intent_model.py`)
- `services/event_bus.py` — Preserved synchronous `subscribe()`, `unsubscribe()`, and `stream()`, added `_async_subscribers` (`(loop, asyncio.Queue(maxsize=100))`), `_enqueue_async()` drop-oldest eviction executed on subscriber event loops via `loop.call_soon_threadsafe(...)`, stale/closed loop pruning, and `stream_async()` supporting `heartbeat_seconds`, `customer_id` isolation, `is_disconnected`, and `CancelledError`/`GeneratorExit` cleanup in `finally`. (`7231e1d`)
- `api/routers/stream.py` — Converted `GET /api/v1/stream` (`stream_events`) to `async def`, passing `customer_id=scoped_customer_id` (for `customer` principals) and `is_disconnected=request.is_disconnected` into `event_bus.stream_async()`. (`7231e1d`)
- `ml/intent_model.py` — Added `self._model_lock = threading.RLock()` and `self._train_lock = threading.Lock()`, refactored fitting into `_train_unlocked()` called by both `load_or_train()` and `train()` outside `_model_lock`, persisted `.joblib` bundles via closed `NamedTemporaryFile` + `os.replace()`, added `get_training_stats()`, and updated `predict()` to snapshot `self.pipeline` under `_model_lock`. (`7231e1d`)

### Task 2: SQLite `jobs` Table, Admin Scopes, `JobService` & `JobResponse` (`db/database.py`, `api/security.py`, `services/job_service.py`, `api/schemas/jobs.py`, `api/schemas/__init__.py`)
- `db/database.py` — Added `jobs` table and `idx_jobs_status_created` index in `_init_schema()`, implemented `_hydrate_job`, `create_job`, `get_job`, `list_jobs`, and `update_job`, and preserved `jobs` alongside `api_keys` and `system_settings` in `reset_demo_data()`. (`ff034b5`)
- `api/security.py` — Added `"jobs:read"`, `"webhooks:read"`, and `"webhooks:write"` to `ROLE_SCOPES["admin"]` without altering `customer` or `agent` scopes. (`ff034b5`)
- `services/job_service.py` — Added `JobService` with `threading.Lock` serialization, `enqueue_retrain_job()`, and `run_retrain_job()` managing `queued -> running -> succeeded|failed` transitions and publishing `"model_retrained"` / `"model_retrain_failed"` events to `EventBus`. (`ff034b5`)
- `api/schemas/jobs.py` & `api/schemas/__init__.py` — Added and exported `JobResponse`. (`ff034b5`)

### Task 3: `/api/v1/jobs*`, `202` `POST /api/v1/model/retrain` & Test Updates (`api/routers/jobs.py`, `api/routers/surveys.py`, `api/routers/__init__.py`, `api/dependencies.py`, `api/app.py`, `tests/test_chatbot.py`, `tests/test_security.py`)
- `api/app.py` & `api/dependencies.py` — Wired `JobService` on `app.state.job_service` and added `get_job_service()`. (`a0d4222`)
- `api/routers/jobs.py` & `api/routers/__init__.py` — Registered `/jobs` router with admin-scoped (`jobs:read`) `GET /api/v1/jobs` (`PaginatedResponse[JobResponse]`, optional `status` filter) and `GET /api/v1/jobs/{job_id}` (`404 ENTITY_NOT_FOUND` on missing ID). (`a0d4222`)
- `api/routers/surveys.py` — Updated `POST /api/v1/model/retrain` to `status_code=202`, `response_model=JobResponse`, enqueueing a job and scheduling `job_service.run_retrain_job` via `BackgroundTasks`. (`a0d4222`)
- `tests/test_chatbot.py` & `tests/test_security.py` — Updated `POST /api/v1/model/retrain` assertions from `200` to `202` and added `/api/v1/jobs/{job_id}` polling in `test_survey_feedback_and_model_retraining_loop` to verify `newly_incorporated` and `model_stats`. (`a0d4222`)

## Deviations from Plan

None - plan executed as written. `static/app.js` was left untouched (`git diff 6b2ee0a..HEAD -- static/app.js` is empty). Note: Tasks 1–3 were recorded as per-task commits `7231e1d`, `ff034b5`, and `a0d4222`.

## Known Stubs

None.

## Verification

- **Task 1 (`TRACER_SSE_AND_MODEL_LOCK_OK`):** Verified sync `subscribe()`/`publish()`/`unsubscribe()`, `EventBus.stream_async()` customer isolation (`CUST-101` vs `CUST-201`) and clean disconnect (`len(bus._async_subscribers) == 0`), and concurrent `IntentClassifier.train()` + 8 `IntentClassifier.predict()` worker calls via `ThreadPoolExecutor`.
- **Task 2 (`JOB_SERVICE_OK`):** Verified `ROLE_SCOPES["admin"]` contains `jobs:read`, `webhooks:read`, `webhooks:write` (and `agent` lacks `jobs:read`), `JobService` `queued -> succeeded` lifecycle with `model_retrained` event emission, and `failed` error capture (`RuntimeError('boom')`) without crashing.
- **Wave 1 API/DB Invariants (`WAVE1_API_INVARIANTS_OK`):** Verified `stream_async()` keepalive and 105-event overflow drop-oldest eviction, `idx_jobs_status_created` index, `POST /api/v1/model/retrain` returning `202` (`queued`), `GET /api/v1/jobs/{job_id}` returning `succeeded`, `GET /api/v1/jobs?status=succeeded` pagination, `404 ENTITY_NOT_FOUND`, `403` for `agent`/`customer` keys, and `jobs` preservation across `POST /api/v1/demo/reset`.
- **Full Test Suite:** `python -m unittest discover -s tests -v` -> `Ran 40 tests in 45.282s` — `OK`.

## Self-Check: PASSED
