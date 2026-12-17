---
phase: 02-auth-rbac-security
verified: 2026-12-17T16:45:00Z
status: passed
score: 12/12 must-haves verified
behavior_unverified: 0
overrides_applied: 0
---

# Phase 2: API Key Auth, RBAC Scopes & Security Hardening Verification Report

**Phase Goal:** Secure every endpoint with API key authentication and `customer` / `agent` / `admin` scopes, and resolve all high-severity security and PII bugs.
**Verified:** 2026-12-17T16:45:00Z
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
| --- | --- | --- | --- |
| 1 | `SupportDatabase` creates `api_keys` without an FK on `customer_id`, hashes with SHA-256 or HMAC-SHA256 pepper, verifies with `hmac.compare_digest`, and preserves keys across `reset_demo_data()` | ✓ VERIFIED | `db/database.py` (`hash_api_key`, `_init_schema` lines 170-185, `reset_demo_data` lines 237-253, `authenticate_api_key` lines 822-845); tested by `test_sec01_api_keys_crud_revocation_and_reset_persistence`. |
| 2 | `create_app()` seeds configured bootstrap keys idempotently via `ensure_bootstrap_keys()` (or auto-generates one local admin key with a single `WARNING` if none exist) and never exposes plaintext keys after creation | ✓ VERIFIED | `api/app.py` lines 58-64; `db/database.py` lines 884-938 (`_hydrate_api_key` omits `key_hash`); tested by `test_sec01_ensure_bootstrap_keys_idempotent`. |
| 3 | Unauthenticated or invalid/revoked requests to protected `/api/v1/*` routes return `401` `ErrorEnvelope` (`code="UNAUTHORIZED"`) with `WWW-Authenticate: ApiKey, Bearer` | ✓ VERIFIED | `api/errors.py` (`AuthenticationError` lines 48-65), `api/security.py` (`get_current_principal` lines 87-108); tested by `test_sec01_authentication_headers_and_401_envelopes`. |
| 4 | Admin callers can `POST /api/v1/keys` (`201` with one-time `api_key`), `GET /api/v1/keys` (`200` paginated without `key_hash`), and `DELETE /api/v1/keys/{key_id}` (`200` soft-revoked; `400` on self-revocation), while non-admins receive `403` | ✓ VERIFIED | `api/routers/keys.py` lines 26-85, `api/schemas/keys.py` lines 10-51; tested by `test_sec01_api_keys_crud_revocation_and_reset_persistence` & `test_sec02_full_20_route_rbac_matrix`. |
| 5 | `SETTINGS.enable_demo_endpoints` defaults to `False` in `config.py`, and `create_app(..., enable_demo_endpoints=..., rate_limit_overrides=...)` supports deterministic per-app overrides | ✓ VERIFIED | `config.py` line 61, `.env.example` line 19, `api/app.py` lines 38-100; tested by `test_sec05_rate_limiting_and_demo_endpoint_gating`. |
| 6 | All 20 `/api/v1/*` routes enforce the exact RBAC matrix (`customer`, `agent`, `admin`), leaving only `GET /api/v1/health` public with IP rate limiting | ✓ VERIFIED | Checked all 11 router modules in `api/routers/*.py` (`health`, `keys`, `chat`, `customers`, `handoffs`, `proactive`, `surveys`, `analytics`, `settings`, `stream`); tested across all 20 routes for all 3 roles in `test_sec02_full_20_route_rbac_matrix`. |
| 7 | Cross-customer conversation IDOR is blocked at the HTTP layer (`403 FORBIDDEN`) and in `ChatbotOrchestrator.handle_message` (`PermissionError` -> `403`, unknown ID -> `ValueError` -> `404`), with customer-scoped SSE filtering | ✓ VERIFIED | `api/security.py` (`assert_customer_access`), `api/routers/chat.py`, `api/routers/customers.py`, `api/routers/proactive.py`, `api/routers/surveys.py`, `api/routers/stream.py`, `services/chatbot_orchestrator.py` lines 47-53, `services/event_bus.py` lines 42-62; tested by `test_sec03_cross_customer_idor_protection` & `test_sec03_event_bus_and_sse_stream_customer_isolation`. |
| 8 | `mask_pii()` is applied before `ResolutionConfidenceScorer.score`, `WorkflowEngine.execute`, `HandoffService.send_agent_reply`, and `SurveyFeedbackService.submit_survey`, preserving `ORD-*` and `₹` amounts | ✓ VERIFIED | `services/chatbot_orchestrator.py` lines 70-71, 169-176, 222-227; `services/handoff_service.py` lines 118-131, 161-167; `services/survey_feedback.py` lines 33-40, 52-59; tested by `test_sec04_pii_masking_across_scorer_workflows_handoff_and_surveys` & `test_pii_masking_guardrail_and_persistence`. |
| 9 | Per-app `InMemoryRateLimiter` enforces sliding-window budgets (`key:{key_id}`, `ip:{host}` on `/health`) with tighter `chat`/`retrain` limits returning `429 TOO_MANY_REQUESTS` + `Retry-After` | ✓ VERIFIED | `api/rate_limit.py` lines 17-95, `api/errors.py` lines 89-111, `api/app.py` lines 88-100; tested by `test_sec05_rate_limiting_and_demo_endpoint_gating`. |
| 10 | `POST /api/v1/demo/reset` requires both `admin` (`demo:reset`) scope and `app.state.enable_demo_endpoints == True`, returning `403 FORBIDDEN` when disabled | ✓ VERIFIED | `api/routers/settings.py` lines 45-61; tested by `test_sec05_rate_limiting_and_demo_endpoint_gating`. |
| 11 | `static/app.js` escapes `&`, `<`, `>`, `"`, `'` in `escapeHtml()` and uses `data-*` delegated `addEventListener` handlers with zero inline `on<event>=` attributes in `static/app.js` or `templates/index.html` | ✓ VERIFIED | `static/app.js` lines 22-29, 184, 224, 576, 708, 923-947; `templates/index.html` checked; tested by `test_sec06_static_xss_remediation_and_delegated_listeners`. |
| 12 | All 17 migrated tests (`test_chatbot.py`, `test_api_v1.py`) and new security suite (`test_security.py`) pass via `python -m unittest discover -s tests -v` | ✓ VERIFIED | Direct execution after final edits: `Ran 26 tests in 41.392s` — `OK` (exit code 0). |

**Score:** 12/12 must-haves verified (0 present, behavior-unverified)

### Requirements Coverage (`SEC-01` .. `SEC-06`)

| Requirement | Source Plan(s) | Description | Status | Evidence |
| --- | --- | --- | --- | --- |
| `SEC-01` | 02-01, 02-03 | API Key auth (`X-API-Key` / `Authorization: Bearer`), hashed in SQLite (`api_keys`), bootstrap seeding, `/api/v1/keys` lifecycle | ✓ SATISFIED | `db/database.py`, `api/security.py`, `api/schemas/keys.py`, `api/routers/keys.py`, `api/app.py`, `tests/test_security.py` (`test_sec01_*`) |
| `SEC-02` | 02-01, 02-02, 02-03 | RBAC scopes (`customer`, `agent`, `admin`) across all 20 `/api/v1/*` endpoints | ✓ SATISFIED | `api/security.py` (`ROLE_SCOPES`, `require_scope`), all routers in `api/routers/*.py`, `tests/test_security.py` (`test_sec02_full_20_route_rbac_matrix`) |
| `SEC-03` | 02-02, 02-03 | Cross-customer conversation IDOR fix (`conversation.customer_id == customer_id`) and tenant/SSE isolation | ✓ SATISFIED | `services/chatbot_orchestrator.py`, `services/event_bus.py`, `api/routers/{chat,customers,proactive,surveys,stream}.py`, `tests/test_security.py` (`test_sec03_*`) |
| `SEC-04` | 02-02, 02-03 | `mask_pii()` applied before `ResolutionConfidenceScorer`, `WorkflowEngine`, `HandoffService.send_agent_reply`, and `SurveyFeedbackService.submit_survey` | ✓ SATISFIED | `services/chatbot_orchestrator.py`, `services/handoff_service.py`, `services/survey_feedback.py`, `tests/test_security.py` (`test_sec04_*`) |
| `SEC-05` | 02-01, 02-02, 02-03 | Per-key / per-IP rate limiting (`/chat`, `/model/retrain`, `/health`, default) + `POST /api/v1/demo/reset` gated by `ENABLE_DEMO_ENDPOINTS` + `admin` scope | ✓ SATISFIED | `config.py`, `.env.example`, `api/rate_limit.py`, `api/errors.py`, `api/routers/settings.py`, `tests/test_security.py` (`test_sec05_*`) |
| `SEC-06` | 02-03 | Fix `static/app.js` inline `onclick` XSS attribute injection via `data-*` delegation & quote escaping | ✓ SATISFIED | `static/app.js`, `templates/index.html`, `tests/test_security.py` (`test_sec06_*`) |

### Required Artifacts

| Artifact | Expected | Status | Details |
| --- | --- | --- | --- |
| `config.py` | Security, bootstrap key, demo gate, rate-limit settings (`enable_demo_endpoints=False` default) | ✓ VERIFIED | Substantive & wired into `api/app.py`, `api/security.py`, `api/routers/keys.py`. |
| `.env.example` | Documented `API_KEY_PEPPER`, `BOOTSTRAP_*`, `ENABLE_DEMO_ENDPOINTS=true`, `RATE_LIMIT_*` | ✓ VERIFIED | All Phase 2 variables documented with production safety comment. |
| `db/database.py` | `api_keys` table (no FK on `customer_id`), `hash_api_key`, CRUD, `ensure_bootstrap_keys` | ✓ VERIFIED | Substantive, uses `hmac.compare_digest`, wired to `api/security.py`, `api/routers/keys.py`, `api/app.py`. |
| `api/errors.py` | `DomainError(..., headers=...)`, `AuthenticationError` (401), `RateLimitExceededError` (429) | ✓ VERIFIED | `handle_domain_error` forwards `headers=exc.headers` in `JSONResponse`. |
| `api/security.py` | `Principal`, `ROLE_SCOPES`, `api_key_header`, `bearer_scheme`, `get_current_principal`, `require_scope`, `assert_customer_access` | ✓ VERIFIED | Imported and enforced across all protected routers. |
| `api/rate_limit.py` | Thread-safe `InMemoryRateLimiter`, `rate_limit`, `rate_limit_ip` | ✓ VERIFIED | Wired via `app.state.rate_limiter` across all 20 `/api/v1/*` routes. |
| `api/schemas/keys.py` & `api/schemas/__init__.py` | Pydantic v2 schemas for key creation, listing, and revocation | ✓ VERIFIED | Exported and used in `api/routers/keys.py` and OpenAPI 3.1 schema. |
| `api/routers/*.py` & `api/app.py` | 20 protected `/api/v1/*` routes (plus public `/api/v1/health`), `securitySchemes`, `enable_demo_endpoints` & `rate_limit_overrides` | ✓ VERIFIED | Verified in OpenAPI `/openapi.json` and `TestClient` matrix. |
| `services/chatbot_orchestrator.py`, `handoff_service.py`, `survey_feedback.py`, `event_bus.py` | Ownership check, 4 PII masking paths, customer-scoped SSE filtering | ✓ VERIFIED | Direct spy + persistence + stream tests pass. |
| `static/app.js` & `templates/index.html` | Hardened `escapeHtml()` and `data-*` delegated `addEventListener` handlers | ✓ VERIFIED | Regex scan confirms zero inline `on<event>=` attributes; `/api/*` paths preserved for Phase 5. |
| `tests/test_chatbot.py`, `test_api_v1.py`, `test_security.py` | 26 total tests covering functional flows, API contracts, and `SEC-01`..`SEC-06` | ✓ VERIFIED | All 26 tests pass in full `unittest` run. |

### Key Link Verification

| From | To | Via | Status | Details |
| --- | --- | --- | --- | --- |
| `api/security.py` | `db/database.py` | `get_current_principal` -> `db.authenticate_api_key` | ✓ WIRED | Uses `SETTINGS.api_key_pepper`. |
| `api/routers/*.py` | `api/security.py` | `Security(require_scope(...))` + `assert_customer_access` | ✓ WIRED | Enforced on all 19 protected routes; `/health` uses `rate_limit_ip`. |
| `api/app.py` | `db/database.py` & `api/rate_limit.py` | `db.ensure_bootstrap_keys(...)` & `app.state.rate_limiter` | ✓ WIRED | Executed in `create_app()`. |
| `api/routers/chat.py` | `services/chatbot_orchestrator.py` | `PermissionError` -> `AuthorizationError(403)`, `ValueError` -> `EntityNotFoundError(404)` | ✓ WIRED | Verified by cross-customer and unknown-conversation tests. |
| `api/routers/stream.py` | `services/event_bus.py` | `require_scope("stream:read")` -> `event_bus.stream(customer_id=...)` | ✓ WIRED | Customer role filtered strictly to `principal.customer_id`. |
| `api/routers/settings.py` | `api/app.py` | `request.app.state.enable_demo_endpoints` check | ✓ WIRED | Blocks `/api/v1/demo/reset` with `403` when `False`. |
| `static/app.js` | `templates/index.html` | Delegated `addEventListener` on `#proactiveBanner`, `#customerConversationsList`, `#proactiveAlertsList`, `#handoffList` | ✓ WIRED | Dispatches `[data-action="open-conversation"]` and `[data-action="select-handoff"]`. |

### Anti-Patterns Found

Scan across `config.py`, `db/database.py`, `api/*.py`, `api/routers/*.py`, `api/schemas/*.py`, `services/*.py`, and `static/app.js` found **0** debt markers (`TBD`, `FIXME`, `XXX`, `TODO`, `HACK`, `PLACEHOLDER`) and **0** inline DOM event handlers (`on<event>=`).

### Behavioral & Automated Test Results

Command executed after final edits:

```powershell
python -m unittest discover -s tests -v
```

- **Result:** `Ran 26 tests in 41.392s` — **OK** (exit code `0`)
- **Suite breakdown:**
  - `tests/test_api_v1.py` (`FastAPIV1ContractTests`): 8 tests passed (`test_already_escalated_chat_turn_response_schema`, `test_cors_preflight_and_expose_headers`, `test_error_envelopes_404_422_400_500`, `test_openapi_and_docs_available`, `test_pagination_metadata_across_collections`, `test_payload_limit_413_envelope`, `test_request_id_echo_and_generation`, `test_web_ui_toggle_and_sse_stream`)
  - `tests/test_chatbot.py` (`EnterpriseSupportChatbotTests`): 9 tests passed (`test_angry_customer_empathy_tuning_and_sentiment_trajectory`, `test_confidence_escalation_and_full_live_agent_handoff`, `test_multilingual_detection_and_response`, `test_pii_masking_guardrail_and_persistence`, `test_poor_grammar_and_personalization_autonomous_resolution`, `test_proactive_outreach_detection`, `test_sentiment_helper_detects_urgency_and_anger`, `test_survey_feedback_and_model_retraining_loop`, `test_threshold_tuning_event_bus_and_demo_reset`)
  - `tests/test_security.py` (`SecurityHardeningTests`): 9 tests passed (`test_sec01_api_keys_crud_revocation_and_reset_persistence`, `test_sec01_authentication_headers_and_401_envelopes`, `test_sec01_ensure_bootstrap_keys_idempotent`, `test_sec02_full_20_route_rbac_matrix`, `test_sec03_cross_customer_idor_protection`, `test_sec03_event_bus_and_sse_stream_customer_isolation`, `test_sec04_pii_masking_across_scorer_workflows_handoff_and_surveys`, `test_sec05_rate_limiting_and_demo_endpoint_gating`, `test_sec06_static_xss_remediation_and_delegated_listeners`)

### Advisories & Deferred Scope Notes

1. **Web UI `/api/*` paths & API key input (Planned for Phase 5 / `UI-02`):** `static/app.js` intentionally still calls legacy `/api/*` URLs without an `X-API-Key` header and throws `data.error || "API request failed"`, because migrating the browser consumer to `/api/v1/*` with API key input and `ErrorEnvelope` handling is explicitly scheduled in Phase 5 (`UI-02`).
2. **`GET /api/v1/conversations/{conversation_id}` existence vs ownership order:** `api/routers/customers.py` lines 72-75 returns `404 ENTITY_NOT_FOUND` for unknown `conversation_id` and `403 FORBIDDEN` when a customer requests an existing conversation belonging to another customer. While UUID-based IDs (`CONV-<8hex>`) mitigate enumeration and this matches `02-02-PLAN.md`, returning `403` before existence lookup for `customer`-role callers could further harden against existence probing if sequential IDs were ever introduced.
3. **In-memory rate limiter scope:** `InMemoryRateLimiter` in `api/rate_limit.py` is process-local; multi-worker Uvicorn deployments would need a shared store (e.g., Redis) if horizontal scaling is added later.

### Human Verification Required

None — all Phase 2 requirements (`SEC-01`..`SEC-06`) were programmatically verified against live FastAPI `TestClient` execution, SQLite persistence, service spies, SSE streams, and static JS/HTML checks.

### Gaps Summary

No blocking gaps found. Phase 2 goal achieved (`status: passed`, 12/12 must-haves verified, 26/26 tests passing).

---

_Verified: 2026-12-17T16:45:00Z_
_Verifier: the agent (gsd-verifier)_
