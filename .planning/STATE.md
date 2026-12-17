# Project State

**Last Updated:** 2026-12-17
**Milestone:** 1 — API-Base Transformation
**Current Phase:** Phase 3 — Database Hardening, CRUD APIs & Domain Integrity (Ready to Plan)
**Status:** Phase 2 Complete & Verified (`passed`, `26/26` tests passing)

## Active Context

- **Phase 1 (`01-fastapi-foundation`):** Completed & verified (`API-01`..`API-05`).
- **Phase 2 (`02-auth-rbac-security`):** Completed & verified (`SEC-01`..`SEC-06`):
  - `db/database.py`: Added `api_keys` table (no cascading FK on `customer_id`), `hash_api_key`, `create_api_key`, `authenticate_api_key`, `list_api_keys`, `revoke_api_key`, and `ensure_bootstrap_keys`.
  - `api/security.py`, `api/errors.py`, `api/schemas/keys.py`, `api/routers/keys.py`: Dual `X-API-Key` + `Authorization: Bearer` authentication, `customer`/`agent`/`admin` RBAC scopes across all 20 `/api/v1/*` routes, `401`/`403`/`429` uniform error envelopes, and `/api/v1/keys` CRUD.
  - `api/rate_limit.py`: Per-app thread-safe sliding-window `InMemoryRateLimiter` (`default`, `chat`, `retrain` buckets + IP limiting on `/health`).
  - `services/chatbot_orchestrator.py`, `handoff_service.py`, `survey_feedback.py`, `event_bus.py`: Blocked cross-customer conversation IDOR (`403`/`404`), applied `mask_pii()` on all 4 unredacted paths (`scorer.score`, `workflows.execute`, `send_agent_reply`, `submit_survey`), and added customer-scoped SSE stream filtering.
  - `api/routers/settings.py`: Gated `POST /api/v1/demo/reset` behind `ENABLE_DEMO_ENDPOINTS` + `admin` scope.
  - `static/app.js`: Hardened `escapeHtml` (`&quot;`, `&#39;`) and replaced inline `onclick`/`onkeydown` handlers with `data-*` delegated listeners.
  - `tests/`: Updated `tests/test_chatbot.py` & `tests/test_api_v1.py` with authenticated headers and added `tests/test_security.py` (9 tests); full suite `26/26` passing (`python -m unittest discover -s tests -v`).
  - Verification report written to `.planning/phases/02-auth-rbac-security/02-VERIFICATION.md`.

## Next Action

Run `/gsd-plan-phase 3` (or `/gsd-discuss-phase 3`) to design and execute **Phase 3: Database Hardening, CRUD APIs & Domain Integrity** (`DATA-01`..`DATA-05`).
