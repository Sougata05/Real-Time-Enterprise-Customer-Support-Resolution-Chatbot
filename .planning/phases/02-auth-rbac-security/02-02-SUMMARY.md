---
phase: 02-auth-rbac-security
plan: 02
status: complete
subsystem: api-security
tags: [fastapi, rbac, idor, pii-masking, rate-limiting, sse]
requires:
  - 02-auth-rbac-security/02-01
provides:
  - Thread-safe per-app InMemoryRateLimiter with key-based and IP-based FastAPI dependencies
  - Full 20-route RBAC scope enforcement and customer ownership isolation across /api/v1/*
  - Conversation ownership invariant (PermissionError -> 403, ValueError -> 404) in ChatbotOrchestrator
  - Consistent mask_pii() coverage across scorer, workflows, agent replies, and survey feedback
  - Customer-scoped SSE EventBus.stream(customer_id=...) filtering and demo reset gating
affects:
  - 02-03-PLAN
tech-stack:
  added: []
  patterns: [per-app InMemoryRateLimiter on app.state, Security(require_scope(...)) + assert_customer_access, customer-scoped SSE EventBus]
key-files:
  created:
    - api/rate_limit.py
  modified:
    - api/app.py
    - api/routers/health.py
    - api/routers/keys.py
    - api/routers/analytics.py
    - api/routers/settings.py
    - api/routers/stream.py
    - api/routers/chat.py
    - api/routers/customers.py
    - api/routers/handoffs.py
    - api/routers/proactive.py
    - api/routers/surveys.py
    - services/chatbot_orchestrator.py
    - services/handoff_service.py
    - services/survey_feedback.py
    - services/event_bus.py
decisions:
  - "Attach InMemoryRateLimiter directly to app.state.rate_limiter inside create_app() so isolated TestClient apps never collide on testclient IP."
  - "Publish one proactive_alert SSE event per affected customer_id in POST /api/v1/proactive/scan so customer-scoped subscribers receive only their own counts."
  - "Evaluate stream:read scope and rate_limit('default') in GET /api/v1/stream before instantiating StreamingResponse so rejected callers receive JSON ErrorEnvelope."
metrics:
  completed_date: 2026-12-17
---

# Phase 2 Plan 02: Rate Limiting, Full RBAC Matrix, IDOR & PII Hardening Summary

**Plan:** `02-02-PLAN.md` (Wave 2)
**Status:** Complete (`RATE_LIMIT_AND_ADMIN_OK`, `SERVICES_AND_STREAM_OK`, `ROUTER_RBAC_OK`, `ALL_WAVE2_INVARIANTS_OK`)
**One-liner:** Per-app sliding-window `InMemoryRateLimiter`, full 20-route RBAC & customer ownership enforcement, `ChatbotOrchestrator` conversation IDOR blocks (`403`/`404`), consistent `mask_pii()` across all 4 unredacted service paths, customer-scoped SSE filtering, and `enable_demo_endpoints` gating on `/api/v1/demo/reset`.

## Delivered Artifacts

### Rate Limiting & Admin/Demo Guards (`api/rate_limit.py`, `api/app.py`, `api/routers/health.py`, `keys.py`, `analytics.py`, `settings.py`)
- `api/rate_limit.py` — Added thread-safe sliding-window `InMemoryRateLimiter` (`threading.Lock` + `defaultdict(deque)` + `time.monotonic()`) and FastAPI dependencies `rate_limit(bucket)` (keyed by `key:{principal.key_id}`) and `rate_limit_ip(bucket)` (keyed by `ip:{host}`), raising `RateLimitExceededError` (`429 TOO_MANY_REQUESTS` + `Retry-After`).
- `api/app.py` — Wired `app.state.rate_limiter` in `create_app()` combining `SETTINGS.rate_limit_*` defaults (`default: 120`, `chat: 30`, `retrain: 5`) with `rate_limit_overrides`.
- `api/routers/health.py` — Kept `GET /api/v1/health` public with `dependencies=[Depends(rate_limit_ip("default"))]`.
- `api/routers/keys.py` — Applied `Depends(rate_limit("default"))` to `POST /keys`, `GET /keys`, and `DELETE /keys/{key_id}`.
- `api/routers/analytics.py` — Enforced `require_scope("analytics:read")` on `GET /analytics` and `require_scope("kb:read")` on `GET /kb/docs` with `rate_limit("default")`.
- `api/routers/settings.py` — Enforced `require_scope("settings:write")` on `POST /settings/threshold` and both `require_scope("demo:reset")` and `request.app.state.enable_demo_endpoints == True` (`403 FORBIDDEN` when disabled) on `POST /demo/reset`.

### Domain Service IDOR, PII Masking & SSE Isolation (`services/*.py`, `api/routers/stream.py`)
- `services/chatbot_orchestrator.py` — Enforced conversation existence (`ValueError` -> `404`) and ownership (`conv["customer_id"] != customer_id` -> `PermissionError` -> `403`) in `handle_message`; passed `safe_text` instead of raw `message_text` to `self.scorer.score(...)` and `self.workflows.execute(...)`.
- `services/handoff_service.py` — Applied `mask_pii()` to `reply_text` (attaching `pii_redactions` metadata when present) and `resolution_notes` inside `send_agent_reply` prior to persistence.
- `services/survey_feedback.py` — Applied `mask_pii()` to `comment` before `save_survey(...)` and defensively to `first_msg["text"]` before `add_feedback_record(...)` inside `submit_survey`.
- `services/event_bus.py` & `api/routers/stream.py` — Extended `EventBus.stream(heartbeat_seconds=15.0, customer_id=None)` to filter out events lacking a matching `payload["customer_id"]`; enforced `require_scope("stream:read")` and `rate_limit("default")` prior to `StreamingResponse` and passed `principal.customer_id` when `principal.role == "customer"`.

### Domain Router RBAC & Ownership (`api/routers/chat.py`, `customers.py`, `handoffs.py`, `proactive.py`, `surveys.py`)
- `api/routers/chat.py` — Enforced `chat:write` + `rate_limit("chat")` + `assert_customer_access`, mapped `PermissionError` -> `AuthorizationError` (`403`) and `ValueError` -> `EntityNotFoundError` (`404`), and added `customer_id` to `handoff_updated` events.
- `api/routers/customers.py` — Restricted `GET /customers` to `allowed_roles=("agent", "admin")`; enforced `customers:read` + pre-lookup `assert_customer_access` on `GET /customers/{customer_id}`; enforced `conversations:read` + `404`-then-`assert_customer_access` on `GET /conversations/{conversation_id}`.
- `api/routers/handoffs.py` — Enforced `handoffs:read` / `handoffs:write` + `rate_limit("default")` and included `customer_id` in `handoff_updated` events for `claim` and `reply`.
- `api/routers/proactive.py` — Enforced `proactive:read` + forced `effective_customer_id = principal.customer_id` for `customer` callers on `GET /proactive/alerts`; enforced `proactive:write` on `POST /proactive/scan` and published one `proactive_alert` event per `customer_id`.
- `api/routers/surveys.py` — Enforced `surveys:write` + conversation lookup (`404`) + `assert_customer_access` on `POST /surveys`; enforced `model:retrain` + `rate_limit("retrain")` on `POST /model/retrain`.

## Deviations from Plan

None - plan executed as written. Note: commits were not created directly on `main` per the pre-commit protected-branch safety assertion (`HEAD` is on `main`); `tests/test_chatbot.py` and `tests/test_api_v1.py` await Wave 3 (`02-03-PLAN.md`) auth header updates.

## Known Stubs

None.

## Verification

- Task 1 (`RATE_LIMIT_AND_ADMIN_OK`): Verified `POST /api/v1/demo/reset` returns `403` when `enable_demo_endpoints=False` even with an `admin` key, and `GET /api/v1/health` enforces IP rate limits returning `429` (`TOO_MANY_REQUESTS`) with `Retry-After >= 1` (temp dir cleaned up).
- Task 2 (`SERVICES_AND_STREAM_OK`): Verified `ChatbotOrchestrator.handle_message` redacts PAN while preserving `ORD-1002`, raises `PermissionError` on cross-customer `conversation_id`, and `EventBus.stream(..., customer_id='CUST-101')` yields only `CUST-101` events while dropping `CUST-201` events (temp dir cleaned up).
- Task 3 (`ROUTER_RBAC_OK`): Verified `customer` key receives `403` on `/customers`, `/customers/CUST-201`, `/handoffs`, and cross-customer `/chat`, and `200` on own `/chat` (temp dir cleaned up).
- Wave 2 Cross-Cutting Invariants (`ALL_WAVE2_INVARIANTS_OK`): Verified `401` on unauthenticated calls, `agent` blocked (`403`) on `/analytics`, `/settings/threshold`, `/model/retrain`, allowed (`200`) on `/kb/docs`; cross-customer `403` on `/conversations/{id}`, `/surveys`, `/proactive/alerts?customer_id=...`; `404` on unknown `conversation_id`; `mask_pii()` on survey `comment`, `HandoffService.send_agent_reply` `reply_text` & `resolution_notes`; `200` on `/demo/reset` when `enable_demo_endpoints=True`; and `429` on `retrain` and `chat` budgets (temp dir cleaned up).

## Self-Check: PASSED
