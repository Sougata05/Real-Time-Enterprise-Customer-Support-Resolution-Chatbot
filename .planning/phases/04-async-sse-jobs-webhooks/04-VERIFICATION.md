---
phase: 04-async-sse-jobs-webhooks
verified: 2026-12-19T16:25:00Z
status: passed
score: 15/15 must-haves verified
behavior_unverified: 0
overrides_applied: 0
advisory:
  - finding: "Health and analytics routers read intent_clf.training_stats directly instead of calling intent_clf.get_training_stats()"
    category: architectural
    reason: "api/routers/health.py:34 and api/routers/analytics.py:47 read the attribute directly; safe under atomic pointer swap of unmutated dict, but calling get_training_stats() would fully encapsulate RLock-guarded reads."
    evidence_status: "observed in code inspection"
  - finding: "RetrainResponse schema in api/schemas/surveys.py remains exported while POST /api/v1/model/retrain returns JobResponse"
    category: other
    reason: "api/schemas/surveys.py:65-69 and api/schemas/__init__.py retain RetrainResponse; non-breaking for imports, currently unused by routers."
    evidence_status: "observed in code inspection"
  - finding: "Pre-connect DNS SSRF validation does not pin the resolved IP at the socket layer"
    category: security
    reason: "services/webhook_service.py:193-199 re-validates DNS via socket.getaddrinfo immediately before httpx.AsyncClient.post when transport is None; leaves a narrow theoretical DNS-rebinding TOCTOU window on live external targets."
    evidence_status: "observed in code inspection"
---

# Phase 4: Async SSE Streaming, Background Retraining & Webhooks Verification Report

**Phase Goal:** Make real-time streaming, model retraining, and external event notifications production-friendly for API consumers.
**Verified:** 2026-12-19T16:25:00Z
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Source Plan | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | `EventBus` supports sync `subscribe()`/`unsubscribe()`/`stream()` and async `stream_async()` backed by `(AbstractEventLoop, asyncio.Queue(maxsize=100))`, marshaling cross-thread `publish()` via `loop.call_soon_threadsafe(_enqueue_async, ...)` with drop-oldest eviction and immediate disconnect cleanup. | 04-01 | ✓ VERIFIED | `services/event_bus.py:16-137`; exercised by `test_rt01_event_bus_async_fanout_overflow_isolation_keepalive_and_cleanup` |
| 2 | `GET /api/v1/stream` runs as an `async def` FastAPI endpoint passing `request.is_disconnected` and customer scoping into `EventBus.stream_async()`. | 04-01 | ✓ VERIFIED | `api/routers/stream.py:16-35`; exercised by `test_rt01_http_stream_customer_isolation_and_disconnect_cleanup` and `test_sec03_event_bus_and_sse_stream_customer_isolation` |
| 3 | `IntentClassifier` guards `pipeline`/`training_stats` swaps with `RLock`, serializes `train()`/`load_or_train()` with `Lock`, persists `.joblib` atomically via temp file + `os.replace()`, and snapshots `pipeline` in `predict()`. | 04-01 | ✓ VERIFIED | `ml/intent_model.py:147-254`; exercised by `test_rt02_concurrent_intent_predict_during_train` |
| 4 | `SupportDatabase` initializes `jobs` + `idx_jobs_status_created` with CRUD methods, preserves `jobs` across `reset_demo_data()`, and `ROLE_SCOPES["admin"]` includes `jobs:read`, `webhooks:read`, `webhooks:write`. | 04-01 | ✓ VERIFIED | `db/database.py:297-308,359,461-482,1701-1797`; `api/security.py:41-66` |
| 5 | `POST /api/v1/model/retrain` enqueues a `queued` job, schedules `JobService.run_retrain_job` via `BackgroundTasks`, and returns `202 JobResponse`; `GET /api/v1/jobs*` enforces `jobs:read` (admin only). | 04-01 | ✓ VERIFIED | `services/job_service.py:16-82`; `api/routers/surveys.py:66-76`; `api/routers/jobs.py:20-50`; exercised by `test_rt02_retrain_202_job_polling_pagination_rbac_and_missing_404` and `test_rt02_job_service_failure_transition_and_event_publish` |
| 6 | Existing tests updated for `200 -> 202` retrain pass without touching `static/app.js`. | 04-01 | ✓ VERIFIED | `tests/test_chatbot.py:209-223`; `tests/test_security.py:288,858`; `git diff --stat 190b666..HEAD -- static/app.js` is empty; `test_sec06_static_xss_remediation_and_delegated_listeners` passes |
| 7 | `Settings` and `.env.example` define `allow_private_webhook_urls`, `webhook_timeout_seconds`, and `webhook_max_attempts`. | 04-02 | ✓ VERIFIED | `config.py:72-76`; `.env.example:41-43` |
| 8 | `SupportDatabase` initializes `webhooks` and `webhook_deliveries` tables + indexes with full CRUD/delivery methods, preserving them across `reset_demo_data()`. | 04-02 | ✓ VERIFIED | `db/database.py:310-335,360-361,461-482,1799-1947` |
| 9 | `WebhookService` validates URLs against SSRF (scheme, userinfo, hostnames, restricted/IPv4-mapped ranges, pre-connect DNS check), signs `f"{timestamp}.{raw_body}"` with HMAC-SHA256, sets `follow_redirects=False`, retries transient 5xx/network errors, and records deliveries. | 04-02 | ✓ VERIFIED | `services/webhook_service.py:22-306`; exercised by `test_rt03_ssrf_blocking_and_no_redirect_enforcement` and `test_rt03_hmac_signature_5xx_retry_and_delivery_log` |
| 10 | `POST/GET/DELETE /api/v1/webhooks` and `GET /api/v1/webhooks/{webhook_id}/deliveries` enforce admin-only `webhooks:write`/`webhooks:read`, return `secret` once on `201` and omit it on `GET`, and `create_app(..., webhook_transport=...)` supports `MockTransport` DI. | 04-02 | ✓ VERIFIED | `api/schemas/webhooks.py:17-80`; `api/routers/webhooks.py:27-96`; `api/app.py:47,91-107`; `api/dependencies.py:61-63` |
| 11 | Domain `BackgroundTasks` triggers dispatch `handoff.escalated` (new escalation only), `handoff.resolved` (`resolve_ticket=True` only), `proactive.alert_created` (once per new alert), and `survey.submitted`. | 04-02 | ✓ VERIFIED | `api/routers/chat.py:35-87`; `api/routers/handoffs.py:122-134`; `api/routers/proactive.py:68-78`; `api/routers/surveys.py:55-62`; exercised by `test_rt03_all_four_domain_event_triggers_and_no_duplicate_escalation` |
| 12 | `tests/test_api_v1.py` asserts OpenAPI 3.1 registration of `/api/v1/jobs*` and `/api/v1/webhooks*`. | 04-03 | ✓ VERIFIED | `tests/test_api_v1.py:72-76` |
| 13 | `tests/test_security.py` enforces `(403, 403, 200/201)` RBAC across `/api/v1/jobs*` and `/api/v1/webhooks*` (including `DELETE` and `/deliveries`). | 04-03 | ✓ VERIFIED | `tests/test_security.py:353-418` |
| 14 | `tests/test_realtime_webhooks.py` covers `RT-01`, `RT-02`, and `RT-03` end-to-end. | 04-03 | ✓ VERIFIED | `tests/test_realtime_webhooks.py:34-746` (9 tests, all passing) |
| 15 | Full `unittest` suite passes completely with `static/app.js` unmodified. | 04-03 | ✓ VERIFIED | `python -m unittest discover -s tests -v` -> `Ran 49 tests in 56.259s` (`OK`, exit code 0) |

**Score:** 15/15 truths verified (0 present, behavior-unverified)

### Required Artifacts

| Artifact | Expected | Status | Details |
| --- | --- | --- | --- |
| `services/event_bus.py` | Dual sync/async `EventBus` | ✓ VERIFIED | Preserves sync `subscribe`/`unsubscribe`/`stream`; adds `_async_subscribers`, `_enqueue_async`, `stream_async`, stale loop pruning |
| `api/routers/stream.py` | Async `GET /api/v1/stream` | ✓ VERIFIED | `async def stream_events` passes `customer_id` scope & `request.is_disconnected` to `event_bus.stream_async` |
| `ml/intent_model.py` | Thread-safe `IntentClassifier` | ✓ VERIFIED | `_model_lock` (`RLock`), `_train_lock` (`Lock`), `get_training_stats()`, closed `NamedTemporaryFile` + `os.replace()` |
| `db/database.py` | `jobs`, `webhooks`, `webhook_deliveries` | ✓ VERIFIED | Tables, indexes (`idx_jobs_status_created`, `idx_webhooks_active`, `idx_webhook_deliveries_webhook`), CRUD methods, `reset_demo_data()` preservation |
| `api/security.py` | Admin RBAC scopes | ✓ VERIFIED | `ROLE_SCOPES["admin"]` includes `jobs:read`, `webhooks:read`, `webhooks:write`; `customer`/`agent` untouched |
| `services/job_service.py` | Background retrain `JobService` | ✓ VERIFIED | Serialized `run_retrain_job` transitions `queued -> running -> succeeded|failed` and publishes `model_retrained`/`model_retrain_failed` |
| `api/schemas/jobs.py` | `JobResponse` schema | ✓ VERIFIED | Validated Pydantic v2 model exported via `api/schemas/__init__.py` |
| `api/routers/jobs.py` | `/api/v1/jobs*` endpoints | ✓ VERIFIED | Paginated `GET /api/v1/jobs` (optional `status`) and `GET /api/v1/jobs/{job_id}` (`404` on missing), both `jobs:read` |
| `api/routers/surveys.py` | `202` retrain + `survey.submitted` | ✓ VERIFIED | `POST /api/v1/model/retrain` returns `202 JobResponse`; `POST /api/v1/surveys` dispatches `survey.submitted` |
| `config.py` & `.env.example` | Webhook configuration | ✓ VERIFIED | `ALLOW_PRIVATE_WEBHOOK_URLS=false`, `WEBHOOK_TIMEOUT_SECONDS=5.0`, `WEBHOOK_MAX_ATTEMPTS=3` |
| `services/webhook_service.py` | SSRF validator & signed dispatcher | ✓ VERIFIED | `validate_webhook_url`, `sign_webhook_payload`, `WebhookService.register_webhook` & `dispatch_event` |
| `api/schemas/webhooks.py` | Webhook Pydantic v2 schemas | ✓ VERIFIED | `WebhookCreateRequest`, `WebhookSummarySchema`, `WebhookCreateResponse`, `WebhookDeleteResponse`, `WebhookDeliverySchema` |
| `api/routers/webhooks.py` | `/api/v1/webhooks*` CRUD + deliveries | ✓ VERIFIED | `POST` (`201`), `GET` (secret omitted), `DELETE` (`200`), `GET .../deliveries` (`PaginatedResponse`), admin-only |
| `api/app.py` & `api/dependencies.py` | DI wiring & `webhook_transport` | ✓ VERIFIED | `create_app(..., webhook_transport=...)` attaches `job_service` and `webhook_service` to `app.state`; dependency getters wired |
| `api/routers/chat.py` | `handoff.escalated` trigger | ✓ VERIFIED | Compares `prev_handoff` vs post-turn `handoff_id` so follow-up turns do not re-emit `handoff.escalated` |
| `api/routers/handoffs.py` | `handoff.resolved` trigger | ✓ VERIFIED | Dispatches `handoff.resolved` in `reply_handoff` strictly when `payload.resolve_ticket` is `True` |
| `api/routers/proactive.py` | `proactive.alert_created` trigger | ✓ VERIFIED | Dispatches `proactive.alert_created` once per newly created alert returned by `scan_and_notify` |
| `api/routers/__init__.py` | Router registration | ✓ VERIFIED | Includes `jobs_router` and `webhooks_router` under `/api/v1` |
| `tests/test_realtime_webhooks.py` | Phase 4 test suite | ✓ VERIFIED | 9 dedicated unit/integration tests covering `RT-01`, `RT-02`, and `RT-03` |
| `static/app.js` | Untouched in Phase 4 | ✓ VERIFIED | `git log -n 1 --oneline -- static/app.js` is `190b666` (Phase 2); `git diff --stat 190b666..HEAD -- static/app.js` is empty |

### Key Link Verification

| From | To | Via | Status | Details |
| --- | --- | --- | --- | --- |
| `api/routers/stream.py` | `services/event_bus.py` | `StreamingResponse(event_bus.stream_async(...))` | ✓ WIRED | Passes `customer_id=scoped_customer_id` and `is_disconnected=request.is_disconnected` |
| `api/routers/surveys.py` | `services/job_service.py` | `BackgroundTasks.add_task(job_service.run_retrain_job, ...)` | ✓ WIRED | Enqueues job and schedules background execution returning `202` |
| `services/job_service.py` | `ml/intent_model.py` | `survey_service.retrain_from_feedback()` -> `IntentClassifier.train()` | ✓ WIRED | Lock-serialized training + atomic model swap + EventBus notifications |
| `api/routers/jobs.py` | `db/database.py` | `db.list_jobs` / `db.get_job` | ✓ WIRED | Paginated listing and `404 ENTITY_NOT_FOUND` lookup |
| `api/routers/webhooks.py` | `services/webhook_service.py` | `webhook_service.register_webhook(...)` | ✓ WIRED | Maps `ValueError` to `DomainValidationError` (`400`) |
| `api/app.py` | `services/webhook_service.py` | `create_app(..., webhook_transport=...)` | ✓ WIRED | Reads `SETTINGS` webhook options and injects optional `MockTransport` |
| `api/routers/{chat,handoffs,proactive,surveys}.py` | `services/webhook_service.py` | `BackgroundTasks.add_task(webhook_service.dispatch_event, ...)` | ✓ WIRED | All 4 domain events fire asynchronously after persistence |
| `services/webhook_service.py` | `db/database.py` | `list_active_webhooks_for_event` & `record_webhook_delivery` | ✓ WIRED | Queries matching active subscriptions and persists every delivery result |

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
| --- | --- | --- | --- | --- |
| `RT-01` | 04-01, 04-03 | Async-compatible `EventBus` and `GET /api/v1/stream` SSE with role/customer filtering and clean disconnect handling | ✓ SATISFIED | `services/event_bus.py`, `api/routers/stream.py`, `test_rt01_*`, `test_sec03_event_bus_and_sse_stream_customer_isolation` |
| `RT-02` | 04-01, 04-03 | Offload `POST /api/v1/model/retrain` to background job tracker returning `202 Accepted` with `GET /api/v1/jobs/{job_id}` and thread-safe model swap | ✓ SATISFIED | `ml/intent_model.py`, `db/database.py`, `services/job_service.py`, `api/routers/jobs.py`, `api/routers/surveys.py`, `test_rt02_*` |
| `RT-03` | 04-02, 04-03 | Outbound webhook subscriptions (`POST/GET/DELETE /api/v1/webhooks`) with HMAC-SHA256 signatures for `handoff.escalated`, `handoff.resolved`, `proactive.alert_created`, and `survey.submitted` | ✓ SATISFIED | `config.py`, `db/database.py`, `services/webhook_service.py`, `api/schemas/webhooks.py`, `api/routers/webhooks.py`, `api/routers/{chat,handoffs,proactive,surveys}.py`, `test_rt03_*` |

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
| --- | --- | --- | --- | --- |
| `api/routers/health.py`, `api/routers/analytics.py` | 34, 47 | Direct `intent_clf.training_stats` attribute read instead of `get_training_stats()` | ℹ️ Info | Safe under atomic pointer swap of unmutated dict; non-blocking advisory |
| `api/schemas/surveys.py` | 65-69 | `RetrainResponse` schema unused by current `202` router | ℹ️ Info | Retained for schema module compatibility; non-blocking advisory |
| `services/webhook_service.py` | 193-199 | Pre-connect DNS resolution check without socket-level IP pinning | ℹ️ Info | Narrow theoretical DNS-rebinding TOCTOU window on live external URLs; non-blocking advisory |

Debt marker scan (`TBD|FIXME|XXX|TODO|HACK|PLACEHOLDER`, case-sensitive) across all Phase 4 files: **0 matches**.

### Behavioral Spot-Checks & Full Test Suite

Executed `python -m unittest discover -s tests -v` after all Phase 4 edits:

- **Command:** `python -m unittest discover -s tests -v`
- **Result:** `Ran 49 tests in 56.259s` — `OK` (exit code `0`)
- **Module Breakdown:**
  - `tests.test_api_v1`: 8/8 passed (includes OpenAPI registration of `/api/v1/jobs*` and `/api/v1/webhooks*`)
  - `tests.test_chatbot`: 9/9 passed (includes `202` retrain + `/api/v1/jobs/{job_id}` polling)
  - `tests.test_data_integrity`: 13/13 passed
  - `tests.test_realtime_webhooks`: 9/9 passed (`RT-01`, `RT-02`, `RT-03`)
  - `tests.test_security`: 10/10 passed (includes Phase 4 RBAC matrix and `static/app.js` XSS/untouched verification)

### Advisory Notes

1. **Direct `training_stats` read in `health.py` / `analytics.py`:** Consider switching `intent_clf.training_stats` to `intent_clf.get_training_stats()` in `api/routers/health.py` and `api/routers/analytics.py` for full lock encapsulation.
2. **Legacy `RetrainResponse` export:** Consider removing or deprecating `RetrainResponse` in `api/schemas/surveys.py` if no downstream consumers depend on it.
3. **DNS Rebinding Hardening (Live Targets):** For ultra-high-security deployments against untrusted external webhook URLs, a custom `httpx` transport pinning the validated IP from `socket.getaddrinfo` would close the theoretical DNS-rebinding TOCTOU window.

---

_Verified: 2026-12-19T16:25:00Z_
_Verifier: the agent (gsd-verifier)_
