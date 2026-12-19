---
phase: 04-async-sse-jobs-webhooks
plan: 03
status: complete
subsystem: realtime-and-webhook-verification
tags: [tests, openapi, rbac, sse, background-jobs, webhooks, ssrf, hmac-sha256, unittest]
requires:
  - 04-01
  - 04-02
provides:
  - OpenAPI 3.1 contract assertions for /api/v1/jobs, /api/v1/jobs/{job_id}, /api/v1/webhooks, /api/v1/webhooks/{webhook_id}, and /api/v1/webhooks/{webhook_id}/deliveries in tests/test_api_v1.py
  - Admin-only RBAC matrix coverage across /api/v1/jobs*, /api/v1/webhooks*, /deliveries, and DELETE /api/v1/webhooks/{webhook_id} in tests/test_security.py
  - Dedicated 9-test suite tests/test_realtime_webhooks.py covering RT-01 (async SSE fan-out, queue overflow eviction, customer isolation, keepalive, instant disconnect cleanup, sync compatibility), RT-02 (202 Accepted retrain, job polling/pagination/404/failure transition, concurrent IntentClassifier.predict during train), and RT-03 (webhook CRUD, secret omission, 422 validation, SSRF blocks + 302 no-redirect, HMAC-SHA256 verification, 5xx retries, and all 4 domain event triggers)
affects: []
tech-stack:
  added: []
  patterns: [httpx.MockTransport deterministic webhook verification, asyncio.run EventBus.stream_async testing, ThreadPoolExecutor concurrent IntentClassifier.predict during train]
key-files:
  created:
    - tests/test_realtime_webhooks.py
  modified:
    - tests/test_api_v1.py
    - tests/test_security.py
decisions:
  - "Used isolated per-test SQLite databases via create_app(..., webhook_transport=httpx.MockTransport(...)) in tests/test_realtime_webhooks.py so SSRF 302 no-redirect, 5xx retry counts, and multi-event trigger assertions remain completely deterministic offline."
  - "Verified Phase 4 /api/v1/jobs* and /api/v1/webhooks* RBAC checks inside test_sec02_full_20_route_rbac_matrix after POST /api/v1/model/retrain creates a live job row and used explicit client.delete(...) calls for DELETE /api/v1/webhooks/{webhook_id} so customer and agent 403 rejections precede admin deletion."
actuals:
  tokens: 9333
  tasks: 3
  commits: 1
  plan_head_before: 31ffe3edb7b12c2e83920e1f52615571cf8726ee
  plan_head_after: a15950d8654d37d4597dd20c7155c699a3fe9f9a
metrics:
  completed_date: 2026-12-19
---

# Phase 4 Plan 03: OpenAPI, RBAC & Real-Time/Webhook Test Suite Summary

**Plan:** `04-03-PLAN.md` (Wave 3)
**Status:** Complete (`18/18` in `tests.test_api_v1` + `tests.test_security`, `9/9` in `tests.test_realtime_webhooks`, `49/49` total `unittest` cases passing with exit code 0)
**One-liner:** Expanded OpenAPI 3.1 and RBAC regression coverage for `/api/v1/jobs*` and `/api/v1/webhooks*`, added the 9-test `tests/test_realtime_webhooks.py` suite covering `RT-01` through `RT-03`, and verified all 49 `unittest` cases pass with `static/app.js` untouched.

## Delivered Artifacts

### Task 1: OpenAPI & RBAC Matrix Regression Updates (`tests/test_api_v1.py`, `tests/test_security.py`)
- `tests/test_api_v1.py` — Added `"/api/v1/jobs"`, `"/api/v1/jobs/{job_id}"`, `"/api/v1/webhooks"`, `"/api/v1/webhooks/{webhook_id}"`, and `"/api/v1/webhooks/{webhook_id}/deliveries"` to `expected_paths` in `test_openapi_and_docs_available`. (`a15950d`)
- `tests/test_security.py` — Extended `test_sec02_full_20_route_rbac_matrix` to assert `(403, 403, 200)` across `(customer, agent, admin)` for `GET /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`, `GET /api/v1/webhooks`, `GET /api/v1/webhooks/{webhook_id}/deliveries`, `(403, 403, 201)` for `POST /api/v1/webhooks`, and explicit `self.client.delete(...)` assertions `(403, 403, 200)` for `DELETE /api/v1/webhooks/{webhook_id}`. (`a15950d`)

### Task 2: `RT-01` Async SSE & `RT-02` Background Retraining / Concurrent Model Tests (`tests/test_realtime_webhooks.py`)
- `test_rt01_event_bus_async_fanout_overflow_isolation_keepalive_and_cleanup` — Verifies `"event: connected"` handshake, `": keepalive\n\n"` idle heartbeat, cross-thread `publish()` filtering for `CUST-101`, `maxsize=100` drop-oldest eviction over a 120-event burst, `len(bus._async_subscribers) == 0` after `aclose()`, and backward-compatible sync `subscribe()`/`stream()`/`unsubscribe()`. (`a15950d`)
- `test_rt01_http_stream_customer_isolation_and_disconnect_cleanup` — Verifies `GET /api/v1/stream` returns `200 text/event-stream`, isolates events to `CUST-101`, and immediately cleans up `_async_subscribers` on exit without a 15-second stall. (`a15950d`)
- `test_rt02_retrain_202_job_polling_pagination_rbac_and_missing_404` — Verifies `403 FORBIDDEN` for `customer`/`agent` on `/api/v1/model/retrain`, `/api/v1/jobs`, and `/api/v1/jobs/{job_id}`, `202 Accepted` queued job creation, terminal `succeeded` polling with incorporated feedback stats, pagination on `GET /api/v1/jobs?limit=5&offset=0`, and `404 ENTITY_NOT_FOUND` on unknown job IDs. (`a15950d`)
- `test_rt02_job_service_failure_transition_and_event_publish` — Verifies `JobService.run_retrain_job()` transitions to `status == "failed"` with persisted `error_message` and publishes `"model_retrain_failed"` on `EventBus` when retraining raises. (`a15950d`)
- `test_rt02_concurrent_intent_predict_during_train` — Exercises `IntentClassifier.train()` concurrently with 20 `IntentClassifier.predict()` calls via `ThreadPoolExecutor(max_workers=6)` and validates predictions + `get_training_stats()` with zero exceptions. (`a15950d`)

### Task 3: `RT-03` Webhook CRUD, SSRF, HMAC-SHA256, Retry & Domain Trigger Tests (`tests/test_realtime_webhooks.py`)
- `test_rt03_webhook_crud_secret_redaction_validation_and_rbac` — Verifies `403 FORBIDDEN` for non-admin keys, `201` with `whsec_` secret on create, secret omission on `GET /api/v1/webhooks`, `422 REQUEST_VALIDATION_ERROR` on invalid events, `200` delete, and `404 ENTITY_NOT_FOUND` afterwards. (`a15950d`)
- `test_rt03_ssrf_blocking_and_no_redirect_enforcement` — Verifies `400 DOMAIN_VALIDATION_ERROR` on `127.0.0.1`, `localhost`, `169.254.169.254`, `10.0.0.1`, `192.168.1.50`, `[::1]`, and `file://`, plus `follow_redirects=False` stopping at a single `302` attempt recorded as `failed`. (`a15950d`)
- `test_rt03_hmac_signature_5xx_retry_and_delivery_log` — Uses `httpx.MockTransport` returning `500`, `502`, `200` to verify 3 attempts, `attempts == 3` / `status == "succeeded"` in `/deliveries`, and valid `X-ResolveAI-Event`, `X-ResolveAI-Delivery-ID`, `X-ResolveAI-Timestamp`, and `X-ResolveAI-Signature` (`sha256=<hex>` over `f"{ts}.{raw_body}"`). (`a15950d`)
- `test_rt03_all_four_domain_event_triggers_and_no_duplicate_escalation` — Verifies `handoff.escalated` fires once on initial escalation (and not on follow-up turns), `handoff.resolved` fires only when `resolve_ticket=True`, `proactive.alert_created` fires once per newly created alert (0 on immediate rescan), and `survey.submitted` fires on survey creation with valid signatures and delivery logs. (`a15950d`)

## Deviations from Plan

None - plan executed as written. `static/app.js` remained completely untouched (`git diff 31ffe3e..HEAD -- static/app.js` is empty).

## Known Stubs

None.

## Verification

- `python -m unittest tests.test_api_v1 tests.test_security -v` -> `Ran 18 tests in 23.066s` — `OK`
- `python -m unittest tests.test_realtime_webhooks -v` -> `Ran 9 tests in 12.003s` — `OK`
- `python -m unittest discover -s tests -v` -> `Ran 49 tests in 56.633s` — `OK` (`EXIT_CODE=0`, including `test_sec06_static_xss_remediation_and_delegated_listeners` confirming `static/app.js` untouched)

## Self-Check: PASSED
