# Project State

**Last Updated:** 2026-12-17
**Milestone:** 1 — API-Base Transformation
**Current Phase:** Phase 2 — API Key Auth, RBAC Scopes & Security Hardening (Planned & Verified)
**Status:** Phase 1 Complete; Phase 2 planned (`02-01-PLAN.md`, `02-02-PLAN.md`, `02-03-PLAN.md` verified `PASS` against `SEC-01`..`SEC-06`)

## Active Context

- **Phase 1 (`01-fastapi-foundation`):** Completed & verified (`17/17` tests passing).
- **Phase 2 (`02-auth-rbac-security`):** Research completed (`.planning/phases/02-auth-rbac-security/02-RESEARCH.md`) and 3-wave plans verified (`PASS`, 0 blockers, 0 warnings):
  - `02-01-PLAN.md` (Wave 1): `config.py` + `.env.example` security/rate-limit settings, `api_keys` SQLite CRUD + bootstrap seeding (`db/database.py`), `AuthenticationError` / `RateLimitExceededError` (`api/errors.py`), `api/security.py` (`X-API-Key` + `Authorization: Bearer`, `ROLE_SCOPES`, `assert_customer_access`), and `/api/v1/keys` tracer slice.
  - `02-02-PLAN.md` (Wave 2): Per-app `InMemoryRateLimiter` (`api/rate_limit.py`), full 20-route RBAC matrix & ownership guards, `ChatbotOrchestrator` conversation IDOR fix (`403`/`404`), `mask_pii()` across all 4 unredacted paths (`scorer.score`, `workflows.execute`, `send_agent_reply`, `submit_survey`), customer-scoped SSE filtering (`EventBus.stream`), and `ENABLE_DEMO_ENDPOINTS` guard on `/api/v1/demo/reset`.
  - `02-03-PLAN.md` (Wave 3): `static/app.js` `escapeHtml` quoting & `data-*` event delegation (`SEC-06`), authenticated `TestClient` `setUp()` in `tests/test_chatbot.py` & `tests/test_api_v1.py`, and `tests/test_security.py` covering `SEC-01`..`SEC-06`.

## Next Action

Run `/gsd-execute-phase 2` to execute Waves 1–3 of Phase 2.
