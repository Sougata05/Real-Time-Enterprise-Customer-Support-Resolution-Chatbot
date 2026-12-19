---
phase: 04-async-sse-jobs-webhooks
plan: 02
status: complete
subsystem: outbound-webhooks-and-event-triggers
tags: [webhooks, ssrf, hmac-sha256, httpx, sqlite, background-tasks, fastapi, rbac]
requires:
  - 04-01
provides:
  - Webhook runtime settings (allow_private_webhook_urls, webhook_timeout_seconds, webhook_max_attempts) in config.py and .env.example
  - SQLite webhooks and webhook_deliveries tables, idx_webhooks_active/idx_webhook_deliveries_webhook indexes, CRUD repository methods, and reset_demo_data() preservation
  - SSRF-safe WebhookService (scheme/userinfo/host/IP/DNS validation, follow_redirects=False, HMAC-SHA256 signing via X-ResolveAI-* headers, bounded retries, delivery logging)
  - Admin-scoped /api/v1/webhooks CRUD and /deliveries endpoints with one-time whsec_ secret disclosure and create_app(..., webhook_transport=...) DI support
  - BackgroundTasks domain event triggers for handoff.escalated (new escalations only), handoff.resolved, proactive.alert_created, and survey.submitted
affects:
  - 04-03-PLAN
tech-stack:
  added: []
  patterns: [SSRF URL/IP/DNS validation with follow_redirects=False, canonical '<timestamp>.<body>' HMAC-SHA256 signing, httpx.MockTransport DI, FastAPI BackgroundTasks async event dispatch]
key-files:
  created:
    - services/webhook_service.py
    - api/schemas/webhooks.py
    - api/routers/webhooks.py
  modified:
    - config.py
    - .env.example
    - db/database.py
    - api/schemas/__init__.py
    - api/routers/__init__.py
    - api/dependencies.py
    - api/app.py
    - api/routers/chat.py
    - api/routers/handoffs.py
    - api/routers/proactive.py
    - api/routers/surveys.py
decisions:
  - "Allowed .test and unresolved domain hostnames at registration time (require_dns_resolution=False) so offline MockTransport tests succeed, while enforcing live DNS-to-IP SSRF checks (require_dns_resolution=True) immediately before network connects when transport is None."
  - "Caught ValueError inside validate_webhook_url around ipaddress.ip_address(host) solely to distinguish IP literals from hostnames, preventing restricted-IP ValueErrors from being swallowed."
  - "Compared pre-turn and post-turn handoff_id in api/routers/chat.py (prev_handoff is None or prev_handoff['handoff_id'] != handoff['handoff_id']) so follow-up customer messages on already-escalated conversations never re-emit handoff.escalated."
actuals:
  tokens: 32882
  tasks: 3
  commits: 4
  plan_head_before: 0c228abe7534e6ab52c7694741e1bca7f1b0c110
  plan_head_after: cf17671669749974b7d89910f5bca8871604f3c2
metrics:
  completed_date: 2026-12-19
---

# Phase 4 Plan 02: Outbound Webhooks, SSRF Protection, HMAC-SHA256 & Domain Triggers Summary

**Plan:** `04-02-PLAN.md` (Wave 2)
**Status:** Complete (`TRACER_WEBHOOK_DISPATCH_OK`, `TASK1_EDGE_CASES_OK`, `WEBHOOK_API_OK`, `TASK2_RBAC_422_404_OK`, `ALL_4_TRIGGERS_OK`, `40/40` `unittest` cases passing)
**One-liner:** Added persistent outbound webhook subscriptions and delivery logs (`webhooks`, `webhook_deliveries`), an SSRF-validated `httpx.AsyncClient` delivery engine with replay-resistant HMAC-SHA256 signatures, admin-scoped `/api/v1/webhooks*` endpoints, and `BackgroundTasks` triggers for all four domain events.

## Delivered Artifacts

### Task 1: Webhook Config, SQLite Persistence, SSRF Validator & Signed Dispatch (`config.py`, `.env.example`, `db/database.py`, `services/webhook_service.py`)
- `config.py` & `.env.example` — Added `allow_private_webhook_urls` (`ALLOW_PRIVATE_WEBHOOK_URLS=false`), `webhook_timeout_seconds` (`WEBHOOK_TIMEOUT_SECONDS=5.0`), and `webhook_max_attempts` (`WEBHOOK_MAX_ATTEMPTS=3`). (`679c31e`)
- `db/database.py` — Added `webhooks` and `webhook_deliveries` tables (with `ON DELETE CASCADE`), `idx_webhooks_active` and `idx_webhook_deliveries_webhook` indexes, `_hydrate_webhook`/`_hydrate_webhook_delivery`, `create_webhook` (`WH-<8>`), `list_webhooks`, `get_webhook`, `delete_webhook`, `list_active_webhooks_for_event`, `record_webhook_delivery` (`WHD-<8>`), and `list_webhook_deliveries`, while preserving `webhooks` and `webhook_deliveries` in `reset_demo_data()`. (`679c31e`)
- `services/webhook_service.py` — Implemented `ALLOWED_WEBHOOK_EVENTS`, `validate_webhook_url` (blocking non-HTTP schemes, userinfo credentials, `localhost`/`*.localhost`/`*.local`/`metadata.google.internal`, and private/loopback/link-local/multicast/reserved/unspecified/IPv4-mapped IP ranges), `sign_webhook_payload` (`sha256=<hex>` over `f"{timestamp}.{raw_body}"`), and `WebhookService` (`register_webhook` minting `whsec_` secrets and `dispatch_event` sending via `httpx.AsyncClient(follow_redirects=False)` with `X-ResolveAI-*` headers and bounded 5xx/network retries). (`679c31e`)

### Task 2: Webhook Pydantic Schemas, `/api/v1/webhooks*` Endpoints & App DI (`api/schemas/webhooks.py`, `api/schemas/__init__.py`, `api/routers/webhooks.py`, `api/routers/__init__.py`, `api/dependencies.py`, `api/app.py`)
- `api/schemas/webhooks.py` & `api/schemas/__init__.py` — Added and exported `WebhookCreateRequest`, `WebhookSummarySchema` (omitting `secret`), `WebhookCreateResponse` (returning `secret` once), `WebhookDeleteResponse`, and `WebhookDeliverySchema`. (`48a1b94`)
- `api/routers/webhooks.py` & `api/routers/__init__.py` — Registered admin-scoped (`webhooks:write` / `webhooks:read`) endpoints: `POST /api/v1/webhooks` (`201`), `GET /api/v1/webhooks` (`PaginatedResponse[WebhookSummarySchema]`), `DELETE /api/v1/webhooks/{webhook_id}`, and `GET /api/v1/webhooks/{webhook_id}/deliveries` (`PaginatedResponse[WebhookDeliverySchema]`). (`48a1b94`)
- `api/app.py` & `api/dependencies.py` — Added `webhook_transport: httpx.AsyncBaseTransport | None = None` to `create_app(...)`, attached `app.state.webhook_service`, and exposed `get_webhook_service()`. (`48a1b94`)

### Task 3: `BackgroundTasks` Domain Event Triggers (`api/routers/chat.py`, `api/routers/handoffs.py`, `api/routers/proactive.py`, `api/routers/surveys.py`)
- `api/routers/chat.py` — Captured pre-turn `handoff_id` via `db.get_handoff_by_conversation(...)` and scheduled `handoff.escalated` via `BackgroundTasks` strictly when a new escalation occurs on that turn. (`a5afc20`)
- `api/routers/handoffs.py` — Scheduled `handoff.resolved` via `BackgroundTasks` in `reply_handoff(...)` exclusively when `payload.resolve_ticket` is `True` (removing an accidental duplicate block in `claim_handoff`). (`a5afc20`, `cf17671`)
- `api/routers/proactive.py` — Scheduled `proactive.alert_created` once per newly created alert returned by `proactive_engine.scan_and_notify(...)`. (`a5afc20`)
- `api/routers/surveys.py` — Scheduled `survey.submitted` via `BackgroundTasks` after `survey_service.submit_survey(...)` succeeds. (`a5afc20`)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Removed misplaced `resolve_ticket` check inside `claim_handoff`**
- **Found during:** Task 3 full test suite run (`test_api_v1`, `test_chatbot`, `test_security`)
- **Issue:** A multi-match replacement inside `api/routers/handoffs.py` inserted `if payload.resolve_ticket:` into `claim_handoff` (whose `HandoffClaimRequest` lacks `resolve_ticket`), raising `AttributeError` on `POST /api/v1/handoffs/{id}/claim`.
- **Fix:** Removed the extraneous block from `claim_handoff` while keeping the trigger in `reply_handoff`.
- **Files modified:** `api/routers/handoffs.py`
- **Commit:** `cf17671`

`static/app.js` remained completely untouched (`git diff 0c228ab..HEAD -- static/app.js` is empty).

## Known Stubs

None.

## Verification

- **Task 1 (`TRACER_WEBHOOK_DISPATCH_OK` & `TASK1_EDGE_CASES_OK`):** Verified `SETTINGS` attributes, `WebhookService` retry (500 -> 200 across 2 attempts), `X-ResolveAI-Signature` verification via `sign_webhook_payload`, SSRF blocking (`file://`, `ftp://`, userinfo, `127.0.0.1`, `localhost`, `*.localhost`, `*.local`, `169.254.169.254`, `10.0.0.1`, `192.168.1.1`, `::1`, `::ffff:127.0.0.1`, `metadata.google.internal`), `allow_private=True` opt-in, `follow_redirects=False` failing on `302` without following, and `webhooks`/`webhook_deliveries` preservation across `reset_demo_data()`.
- **Task 2 (`WEBHOOK_API_OK` & `TASK2_RBAC_422_404_OK`):** Verified `POST /api/v1/webhooks` (`400 DOMAIN_VALIDATION_ERROR` on `127.0.0.1`, `422` on invalid event name, `201` with `whsec_` secret), `GET /api/v1/webhooks` omitting `secret`, `GET /api/v1/webhooks/{id}/deliveries`, `DELETE /api/v1/webhooks/{id}`, `404` for missing IDs, and `403` for non-admin keys.
- **Task 3 (`ALL_4_TRIGGERS_OK`):** Verified end-to-end delivery with `httpx.MockTransport` across all 4 domain events: `handoff.escalated` emitted once on initial escalation and NOT on follow-up turns, `handoff.resolved` emitted only when `resolve_ticket=True`, `proactive.alert_created` emitted once per new alert (0 on duplicate scan), and `survey.submitted` emitted on survey creation, with every `X-ResolveAI-Signature` and delivery log verified.
- **Full Test Suite:** `python -m unittest discover -s tests -v` -> `Ran 40 tests in 44.406s` — `OK`.

## Self-Check: PASSED
