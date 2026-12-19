---
phase: 05-ui-consumer-tests
plan: 02
status: complete
subsystem: ui-api-v1-consumer-and-sse
tags: [javascript, sse, readablestream, x-api-key, error-envelope, pagination, jobs-polling, sec-06, ui-02]
requires:
  - 05-01
provides:
  - Complete `/api/v1/*` browser client in `static/app.js` using `localStorage` `"resolveai-api-key"` and `X-API-Key` headers
  - Hardened `api()` helper merging headers, parsing response text safely, extracting `ErrorEnvelope` (`data?.error?.message`), and attaching `err.status`, `err.code`, and `err.requestId`
  - `AbortController` + `fetch("/api/v1/stream")` + `ReadableStream.getReader()` / `TextDecoder` SSE parser replacing `EventSource` and halting reconnects on `401`/`403`
  - `PaginatedResponse.items` unpacking, `403` RBAC fallbacks in `loadCustomers()` and `refreshBadges()`, `202` `POST /api/v1/model/retrain` + `pollJobUntilDone()` against `GET /api/v1/jobs/{job_id}`, `PATCH /api/v1/settings`, and public `GET /api/v1/health` sync
  - Updated `test_sec06_static_xss_remediation_and_delegated_listeners` in `tests/test_security.py` enforcing `/api/v1/*`, `X-API-Key`, `getReader`, zero `EventSource`, zero unversioned `/api/` calls, zero `rai_*` secrets, and zero inline `on*=` attributes
affects:
  - 05-03-PLAN
tech-stack:
  added: []
  patterns: [fetch-readablestream-sse-parser, error-envelope-extraction, async-202-job-polling, rbac-403-graceful-fallback]
key-files:
  created: []
  modified:
    - static/app.js
    - tests/test_security.py
decisions:
  - "Replaced EventSource with AbortController-managed fetch('/api/v1/stream') + ReadableStream getReader()/TextDecoder SSE frame parser so X-API-Key headers are sent without leaking credentials in query strings."
  - "Added graceful 403 fallbacks in loadCustomers() (single-customer lookup / proactive-alert ID inference / inline Customer ID lookup) and refreshBadges() (handoffs?status=pending&limit=1 + proactive/alerts?limit=1 .total counts) so agent and customer keys work cleanly."
  - "Wrapped all async UI handlers and SSE event callbacks in try/catch/finally with button disable guards and showToast error feedback."
actuals:
  tokens: 14592
  tasks: 3
  commits: 3
  plan_head_before: a57791c7c24edfa7867126f1fe62ca91db04d47e
  plan_head_after: 1f7b35767e7378cad2d6f2a7ac7836f0af8061fb
metrics:
  completed_date: 2026-12-19
---

# Phase 5 Plan 02: Dashboard `/api/v1/*` Migration, Header-Auth SSE & Security Assertions Summary

**Plan:** `05-02-PLAN.md` (Wave 2)
**Status:** Complete (`APPJS_TRACER_OK`, `APPJS_FULL_MIGRATION_OK`, `node --check static/app.js` passed, `10/10` `tests.test_security` passing, `49/49` full `unittest` suite passing)
**One-liner:** Migrated `static/app.js` exclusively to `/api/v1/*` with `localStorage`-backed `X-API-Key` auth, `ErrorEnvelope` parsing, `PaginatedResponse.items`, `202` `/api/v1/jobs/{job_id}` polling, `fetch` + `ReadableStream` SSE, and updated `tests/test_security.py` `SEC-06` assertions.

## Delivered Artifacts

### Task 1: End-to-End `X-API-Key` Helper, `ErrorEnvelope` & `fetch` + `ReadableStream` SSE Tracer (`static/app.js`)
- Added `API_KEY_STORAGE = "resolveai-api-key"`, `getApiKey()`, `setApiKey(key)`, `clearApiKey()`, and `syncApiKeyInput()` with zero hardcoded `rai_*` secrets. (`a68ed6b`)
- Hardened `api(url, options)` to merge `X-API-Key` and caller headers, parse `res.text()` safely before `JSON.parse`, extract `ErrorEnvelope` (`data?.error?.message`), and attach `err.status`, `err.code`, and `err.requestId`. (`a68ed6b`)
- Replaced `new EventSource(...)` with `connectSSE()` using `AbortController` + `fetch("/api/v1/stream", { headers: { "X-API-Key": apiKey, Accept: "text/event-stream" }, signal })` + `res.body.getReader()` / `TextDecoder`, normalizing `\r\n`, splitting on `\n\n`, ignoring `: keepalive` comments, handling `connected` / `chat_message` / `handoff_updated` / `proactive_alert` / `threshold_updated`, and stopping reconnect loops on `401`/`403`. (`a68ed6b`)
- Wired `#apiKeyInput`, `#saveApiKeyBtn`, `#clearApiKeyBtn`, public `syncHealthSettings()` (`GET /api/v1/health`) on `init()`, and `bootstrapAuthenticatedDashboard()` / `syncAdminSettings()` (`GET /api/v1/settings`). (`a68ed6b`)

### Task 2: Complete `/api/v1/*` Endpoint Migration, Pagination, `202` Polling, `403` Fallbacks & Error Boundaries (`static/app.js`)
- Migrated all customer, conversation, chat, and survey endpoints to `/api/v1/customers?limit=100` (`data.items`), `/api/v1/customers/{id}`, `/api/v1/conversations/{id}`, `/api/v1/chat`, and `/api/v1/surveys`, with `403` fallback in `loadCustomers()` for `customer`-scoped keys. (`c8a0acc`)
- Migrated handoff and proactive endpoints to `/api/v1/handoffs?limit=100` (`data.items`), `/api/v1/handoffs/{id}/claim`, `/api/v1/handoffs/{id}/reply`, `/api/v1/proactive/alerts?limit=100` (`data.items`), and `/api/v1/proactive/scan`. (`c8a0acc`)
- Migrated analytics, async retraining (`POST /api/v1/model/retrain` `202` + `pollJobUntilDone()` polling `GET /api/v1/jobs/{job_id}`), header badges (`refreshBadges()` falling back on `403` to `/api/v1/handoffs?status=pending&limit=1` + `/api/v1/proactive/alerts?limit=1`), `PATCH /api/v1/settings` on `#thresholdSlider`, and `POST /api/v1/demo/reset`. (`c8a0acc`)
- Wrapped all async handlers (`openConversation`, `sendCustomerMessage`, `.chip`, `#submitSurveyBtn`, `loadHandoffs`, `#claimHandoffBtn`, `sendHumanReply`, `loadProactiveAlerts`, `#scanProactiveBtn`, `loadAnalytics`, `#retrainModelBtn`, `#thresholdSlider`, `#resetDemoBtn`) in `try/catch/finally` with button disable guards and `showToast` reporting while preserving `escapeHtml()` (`& < > " '`) and `data-action` event delegation. (`c8a0acc`)

### Task 3: Flipped `SEC-06` / `UI-02` Static Assertions (`tests/test_security.py`)
- Updated `test_sec06_static_xss_remediation_and_delegated_listeners` in `tests/test_security.py` to assert `/api/v1/` presence, zero unversioned `/api/` URLs, zero `new EventSource`, presence of `X-API-Key`, `getReader`, `/api/v1/jobs/`, `data.items`, and `data?.error?.message`, zero `rai_(?:adm|agt|cst)_` secrets in `static/app.js` and `templates/index.html`, and zero inline `on*=` attributes. (`1f7b357`)

## Deviations from Plan

None - plan executed as written.

## Verification & Self-Check

- **Task 1 `<verify><automated>`:** `APPJS_TRACER_OK` (verified `resolveai-api-key`, `X-API-Key`, `/api/v1/stream`, `getReader`, `data?.error?.message`, `/api/v1/health`, `#apiKeyInput`/`#saveApiKeyBtn`/`#clearApiKeyBtn`, zero `new EventSource`, and `node --check static/app.js` exit 0).
- **Task 2 `<verify><automated>`:** `APPJS_FULL_MIGRATION_OK` (verified zero unversioned `/api/` URLs, `data.items`, `/api/v1/jobs/`, `PATCH /api/v1/settings`, `/api/v1/handoffs?status=pending&limit=1`, `/api/v1/proactive/alerts?limit=1`, zero `rai_*` literals, zero inline `on*=` attributes, and `node --check static/app.js` exit 0).
- **Syntax Check:** `node --check static/app.js` -> exit code `0`.
- **Security Suite:** `python -m unittest tests.test_security -v` -> `Ran 10 tests in 14.845s` — `OK`.
- **Full Test Suite:** `python -m unittest discover -s tests -v` -> `Ran 49 tests in 56.371s` — `OK`.

## Self-Check: PASSED
- Verified `static/app.js` and `tests/test_security.py` exist on disk and commits `a68ed6b`, `c8a0acc`, and `1f7b357` are ancestors of `HEAD` (`1f7b357`).
