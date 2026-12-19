# Phase 5: Optional UI Consumer Update & Comprehensive API Test Suite - Research

**Researched:** 2026-12-19
**Domain:** FastAPI optional Jinja2/vanilla-JS UI consumer (`/api/v1/*`, `X-API-Key`, `fetch` + `ReadableStream` SSE, async job polling) and Python `unittest` + `TestClient` comprehensive API/domain verification
**Confidence:** HIGH

## Summary

Phases 1–4 transformed the backend into a FastAPI `/api/v1/*` platform (`API-01`–`API-05`), enforced API key authentication, RBAC scopes, IDOR protection, PII masking, rate limiting, and XSS event-delegation foundations (`SEC-01`–`SEC-06`), hardened SQLite and added CRUD/settings persistence (`DATA-01`–`DATA-05`), and implemented async SSE streaming, `202 Accepted` background retraining jobs, and HMAC-signed outbound webhooks (`RT-01`–`RT-03`). All 49 existing tests across 5 `unittest` modules pass (`Ran 49 tests in 55.767s — OK`), while `static/app.js` and `templates/index.html` were intentionally deferred to Phase 5 (`tests/test_security.py:907` still asserts `self.assertNotIn("/api/v1/", js)`).

Two architectural adjustments and one security constraint govern Phase 5:
1. **`UI-01` (`SERVE_WEB_UI` toggle):** `SETTINGS.serve_web_ui` (`config.py:52`) and conditional router/static mounting (`api/app.py:142-148`) already exist, and `GET /` + `/static/*` are excluded from OpenAPI (`api/routers/ui.py:15`). However, `create_app()` (`api/app.py:41-48`) lacks a `serve_web_ui: bool | None = None` parameter (forcing `tests/test_api_v1.py:319` to monkeypatch `SETTINGS`), and `api/routers/ui.py:22` passes global `SETTINGS.confidence_threshold` rather than the persisted SQLite threshold (`app.state.orchestrator.scorer.threshold`). Adding `serve_web_ui: bool | None = None`, passing the live threshold to `templates/index.html`, and verifying `404 NOT_FOUND` `ErrorEnvelope` for both `GET /` and `GET /static/app.js` makes `UI-01` completely clean.
2. **`UI-02` (Dashboard `/api/v1` migration & browser SSE auth):** Every `fetch` call in `static/app.js` currently targets legacy `/api/*` paths, expects legacy collection keys (`data.customers`, `data.handoffs`, `data.alerts`) instead of `PaginatedResponse[T].items`, expects synchronous `200` retraining instead of `202 JobResponse` + `GET /api/v1/jobs/{job_id}` polling, lacks `X-API-Key` header injection and `ErrorEnvelope` parsing (`data.error.message`), and uses `new EventSource("/api/stream")`. Because browser `EventSource` cannot send custom `X-API-Key` headers and passing secrets in URL query parameters exposes credentials in logs/history (and is rejected by `api/security.py:79-100`), `static/app.js` must replace `EventSource` with `fetch("/api/v1/stream", { headers: { "X-API-Key": ... }, signal })` + a `ReadableStream` SSE frame parser.
3. **`TEST-01` (Comprehensive API & UI Consumer Test Suite):** The 49 existing tests thoroughly cover Phases 1–4 core contracts, RBAC, IDOR, data integrity, and webhooks, leaving targeted gaps documented in `.planning/codebase/TESTING.md` and Phase 5 UI contracts: `create_app(serve_web_ui=...)`, `/static/*` `404` when disabled, `static/app.js` + `templates/index.html` contract and JS syntax checks (`node --check`), untested query filters (`?status=`, `?customer_id=`, `?industry=`), validation/404/clamping edge cases, the remaining 4 autonomous workflows (`sim_activation`, `duplicate_charge_dispute`, `card_freeze_replacement`, `insurance_claim_status`) + `legal_executive_escalation` / `resolved=False`, `de`/`pt` end-to-end chat, plain Aadhaar & `PIN/CVV` PII patterns, and `ResponseAdapter` external LLM + fallback mocking.

**Primary recommendation:** Expose `serve_web_ui: bool | None = None` on `create_app()`, migrate `templates/index.html` + `static/app.js` + `static/styles.css` to `/api/v1/*` with `localStorage`-backed `X-API-Key`, `ErrorEnvelope` handling, `PaginatedResponse.items`, `202` job polling, and `fetch`/`ReadableStream` SSE, flip `tests/test_security.py` assertions to enforce `/api/v1/` usage, and close every remaining `TEST-01` and `.planning/codebase/TESTING.md` coverage gap in a dedicated Phase 5 test expansion.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Optional dashboard toggle (`SERVE_WEB_UI`) & `GET /` + `/static` gating | API / Backend (`api/app.py`, `api/routers/ui.py`, `config.py`) | — | Controls whether UI routes and static files mount at startup; returns `404 ErrorEnvelope` when disabled while keeping `/api/v1/*` and `/docs` headless. |
| API key storage, `X-API-Key` injection, `ErrorEnvelope` parsing, `PaginatedResponse.items` unpacking | Browser / Client (`static/app.js`, `templates/index.html`) | API / Backend (`api/security.py`, `api/errors.py`) | Browser UI stores user-supplied key in `localStorage` and attaches `X-API-Key`; backend remains sole authority for key hashing, RBAC scopes, and error envelope generation. |
| Authenticated SSE streaming (`GET /api/v1/stream`) | Browser / Client (`fetch` + `ReadableStream` SSE parser) | API / Backend (`api/routers/stream.py`, `services/event_bus.py`) | Browser `EventSource` cannot attach `X-API-Key`; client `fetch` streaming preserves header-based auth and `AbortController` lifecycle without weakening `api/security.py`. |
| Async retraining progress (`202` + job polling) | Browser / Client (`static/app.js` poll loop) | API / Backend (`api/routers/surveys.py`, `api/routers/jobs.py`, `services/job_service.py`) | Backend executes `JobService.run_retrain_job` asynchronously; client polls `GET /api/v1/jobs/{job_id}` until `succeeded` or `failed` and refreshes analytics. |
| End-to-end API, domain, and UI consumer verification | Test Suite (`tests/`) | — | `unittest` + FastAPI `TestClient` validates HTTP contracts, security boundaries, ML/workflow branches, and UI static/DOM contracts without external browser dependencies. |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `fastapi` | `>=0.115.6` (`requirements.txt:1`) | ASGI framework, `TestClient`, static mounting, OpenAPI | Already powers all `/api/v1/*` routers and middleware `[VERIFIED: requirements.txt:1]` |
| `jinja2` | `>=3.1.0` (`requirements.txt:3`) | Server-side HTML rendering for `templates/index.html` | Already wired in `api/routers/ui.py:7` `[VERIFIED: api/routers/ui.py:7]` |
| `httpx` | `>=0.28.1` (`requirements.txt:4`) | Backing client for `fastapi.testclient.TestClient` | Required by Starlette/FastAPI `TestClient` `[VERIFIED: requirements.txt:4]` |
| Python `unittest` + `unittest.mock` | Python `3.13.5` stdlib | Test runner, assertions, and external LLM / service mocking | Existing 49 tests across 5 modules use `unittest.TestCase` `[VERIFIED: .planning/codebase/TESTING.md:8-18]` |
| Vanilla ES2020+ DOM + `fetch` + `ReadableStream` | Browser built-in (no build step) | UI consumer in `static/app.js` | Matches existing zero-bundler `templates/index.html` + `static/app.js` architecture `[VERIFIED: templates/index.html:439]` |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `node` (`node --check`) | `v26.15.0` (verified installed) | Offline JS syntax validation during tests/verification | Optional smoke check (`node --check static/app.js`) if `shutil.which("node")` is present `[VERIFIED: local shell]` |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `fetch` + `ReadableStream` SSE parser in `static/app.js` | Query-param `?api_key=` with native `EventSource` | Query-string tokens leak API keys in server/proxy access logs, browser history, and Referer headers, and require weakening `api/security.py`; `fetch` + `ReadableStream` uses standard `X-API-Key` headers cleanly. |
| Vanilla JS + `unittest` static/HTTP verification | Adding Playwright/Selenium or Vite/React | Explicitly out of scope in `.planning/PROJECT.md:39` ("Rebuilding the frontend in React/Next.js"); adding browser binaries creates heavy environment fragility. |

**Installation:** No new Python or npm packages are required for Phase 5.

## `UI-01` Optional UI Toggle Audit

Verified implementation status across `config.py`, `.env.example`, `api/app.py`, and `api/routers/ui.py`:

1. **Environment setting (`config.py:52`, `.env.example:7`):**
   - `config.py:52`: `serve_web_ui: bool = os.getenv("SERVE_WEB_UI", "true").lower() == "true"` `[VERIFIED: config.py:52]`
   - `.env.example:7`: `SERVE_WEB_UI=true` `[VERIFIED: .env.example:7]` — recommend adding an inline comment clarifying `true` serves `/` and `/static`, while `false` runs a pure headless API (`UI-01`).
2. **Application factory parameter gap (`api/app.py:41-48, 142-148`):**
   - Currently `create_app()` accepts `db_path`, `confidence_threshold`, `model_path`, `enable_demo_endpoints`, `rate_limit_overrides`, and `webhook_transport`, but does **not** accept `serve_web_ui: bool | None = None` `[VERIFIED: api/app.py:41-48]`.
   - As a result, `tests/test_api_v1.py:319` had to monkeypatch `SETTINGS`: `with patch.object(SETTINGS, "serve_web_ui", False):` `[VERIFIED: tests/test_api_v1.py:319-328]`.
   - **Action for Phase 5:** Add `serve_web_ui: bool | None = None` to `create_app(...)`, compute `effective_serve_web_ui = SETTINGS.serve_web_ui if serve_web_ui is None else bool(serve_web_ui)`, store `app.state.serve_web_ui = effective_serve_web_ui`, and gate `app.include_router(create_ui_router())` + `app.mount("/static", ...)` on `effective_serve_web_ui`.
3. **OpenAPI exclusion & `404` `ErrorEnvelope` when disabled (`api/routers/ui.py:12-25`, `api/errors.py:184-196`):**
   - `api/routers/ui.py:15` sets `router = APIRouter(include_in_schema=False)` and `app.mount("/static", ...)` is excluded from `/openapi.json` (`tests/test_api_v1.py:56` asserts `self.assertNotIn("/", paths)`) `[VERIFIED: api/routers/ui.py:15, tests/test_api_v1.py:56]`.
   - When `effective_serve_web_ui` is `False`, neither `/` nor `/static/*` is mounted, so `GET /` and `GET /static/app.js` hit Starlette's 404 handler in `api/errors.py:184-196` and return HTTP `404` with `{"error": {"code": "NOT_FOUND", "message": ..., "details": null, "request_id": ...}}` `[VERIFIED: api/errors.py:184-196, tests/test_api_v1.py:325-327]`.
   - `/api/v1/health`, `/docs`, `/redoc`, and `/openapi.json` remain available in headless mode (`api/app.py:52-59, 140`).
4. **Persisted threshold sync in `api/routers/ui.py:17-24`:**
   - Currently `index()` passes `context={"settings": SETTINGS}` (`api/routers/ui.py:22`), so `templates/index.html:45, 47, 176, 181` renders `SETTINGS.confidence_threshold` (`0.65`) even if `system_settings` persisted a different value (e.g. `0.80`) on disk `[VERIFIED: api/routers/ui.py:18-23, templates/index.html:45-47, 176-181]`.
   - **Action for Phase 5:** Pass `confidence_threshold=request.app.state.orchestrator.scorer.threshold` (e.g. via a view-model dict or separate template variable `confidence_threshold`) in `api/routers/ui.py` AND sync via `GET /api/v1/health` during `static/app.js` `init()`.

## `UI-02` Complete `static/app.js` + `templates/index.html` + `static/styles.css` Migration Audit

### Endpoint-by-Endpoint Migration Matrix

Every `fetch(...)` and `EventSource(...)` call currently in `static/app.js` mapped to the verified Phase 1–4 `/api/v1/*` contract:

| # | `static/app.js` Location | Current Call / Expectation | Target `/api/v1/*` Endpoint & Method | Auth Scope (Role) | Required Frontend Adaptation |
|---|--------------------------|---------------------------|--------------------------------------|-------------------|----------------------------|
| 1 | `api()` (`12-20`) | `fetch(url, { headers: { "Content-Type": "application/json" }, ...options })`; `throw new Error(data.error \|\| "API request failed")` | All `/api/v1/*` | Per-route | Merge `headers` instead of overwriting; attach `X-API-Key` from `localStorage` (`"resolveai-api-key"`); safely parse JSON via `res.text()`; extract `data?.error?.message \|\| (typeof data?.detail === "string" ? data.detail : null) \|\| data?.message \|\| "API request failed"`; attach `err.status = res.status` and `err.code = data?.error?.code`. |
| 2 | `loadCustomers()` (`91-107`) | `GET /api/customers` reading `data.customers` | `GET /api/v1/customers?limit=100` (`api/routers/customers.py:31-48`) | `customers:read` (`allowed_roles=("agent", "admin")`) | Read `data.items` (`PaginatedResponse[CustomerSchema]`). **RBAC caveat:** returns `403` for `customer`-scoped keys! Handle `403` gracefully (fallback to customer-ID input / active ID lookup via `GET /api/v1/customers/{id}` rather than crashing `init()`). |
| 3 | `refreshActiveCustomerContext()` (`127-189`) | `GET /api/customers/${state.activeCustomerId}` | `GET /api/v1/customers/${encodeURIComponent(state.activeCustomerId)}` (`api/routers/customers.py:62-78`) | `customers:read` (`customer` own, `agent`, `admin`) | Payload `{customer, conversations, proactive_alerts}` unchanged (`CustomerContextResponse`). Handle `401`/`403` errors cleanly. |
| 4 | `openConversation()` (`267-309`) | `GET /api/conversations/${conversationId}` | `GET /api/v1/conversations/${encodeURIComponent(conversationId)}` (`api/routers/customers.py:176-194`) | `conversations:read` (`customer` own, `agent`, `admin`) | Payload `{conversation, sentiment_trajectory, handoff}` unchanged (`ConversationContextResponse`). Wrap caller clicks in `try/catch`. |
| 5 | `sendCustomerMessage()` (`381-388`) | `POST /api/chat` | `POST /api/v1/chat` (`api/routers/chat.py:22-88`) | `chat:write` (`customer` own, `agent`, `admin`) | Payload `{customer_id, conversation_id, message}` and `ChatResponse` unchanged. Ensure `state.activeCustomerId` is set before sending; handle `429` rate limit & `403` IDOR errors via toast. |
| 6 | `sendCustomerMessage()` (`391`) | `GET /api/conversations/${res.conversation_id}` | `GET /api/v1/conversations/${encodeURIComponent(res.conversation_id)}` | `conversations:read` | Same as #4. |
| 7 | `submitSurveyBtn` (`538-558`) | `POST /api/surveys` | `POST /api/v1/surveys` (`api/routers/surveys.py:28-63`) | `surveys:write` (`customer` own, `agent`, `admin`) | Request/response unchanged (`SurveyResponse`). Now enforces `409 CONFLICT` on duplicate survey per conversation (`UNIQUE(conversation_id)`), surfaced via `ErrorEnvelope` message in toast. |
| 8 | `loadHandoffs()` (`561-594`) | `GET /api/handoffs` reading `data.handoffs` | `GET /api/v1/handoffs?limit=100` (`api/routers/handoffs.py:33-49`) | `handoffs:read` (`agent`, `admin`; `403` for `customer`) | **BREAKING:** Read `data.items` (`PaginatedResponse[HandoffSchema]`). Reset `state.activeHandoffId` if no longer in `state.handoffs`; show friendly RBAC notice on `403`. |
| 9 | `claimHandoffBtn` (`643-653`) | `POST /api/handoffs/${state.activeHandoffId}/claim` | `POST /api/v1/handoffs/${encodeURIComponent(state.activeHandoffId)}/claim` (`api/routers/handoffs.py:52-77`) | `handoffs:write` (`agent`, `admin`) | Payload `{agent_name}` unchanged. **Bug fix:** currently lacks `try/catch` — `409 CONFLICT` on resolved tickets would be an unhandled rejection! Wrap in `try/catch` + toast. |
| 10 | `sendHumanReply()` (`655-682`) | `POST /api/handoffs/${state.activeHandoffId}/reply` | `POST /api/v1/handoffs/${encodeURIComponent(state.activeHandoffId)}/reply` (`api/routers/handoffs.py:80-135`) | `handoffs:write` (`agent`, `admin`) | Payload unchanged. **Bug fix:** currently lacks `try/catch` — wrap in `try/catch` so `409`/`403`/`422` renders error toast. |
| 11 | `sendHumanReply()` (`676`) | `GET /api/conversations/${state.activeConversationId}` | `GET /api/v1/conversations/${encodeURIComponent(state.activeConversationId)}` | `conversations:read` | Same as #4. |
| 12 | `loadProactiveAlerts()` (`688-713`) | `GET /api/proactive/alerts` reading `data.alerts` | `GET /api/v1/proactive/alerts?limit=100` (`api/routers/proactive.py:32-53`) | `proactive:read` (`customer` scoped to self, `agent`, `admin`) | **BREAKING:** Read `data.items` (`PaginatedResponse[ProactiveAlertSchema]`). |
| 13 | `scanProactiveBtn` (`715-722`) | `POST /api/proactive/scan` | `POST /api/v1/proactive/scan` (`api/routers/proactive.py:56-82`) | `proactive:write` (`agent`, `admin`; `403` for `customer`) | Response `{new_alerts, total_alerts}` unchanged. **Bug fix:** wrap in `try/catch` so `403` shows error toast. |
| 14 | `loadAnalytics()` (`725-812`) | `GET /api/analytics` | `GET /api/v1/analytics` (`api/routers/analytics.py:36-50`) | `analytics:read` (`admin` only) | Response `{summary, model_stats, confidence_threshold, feedback_records}` unchanged (`feedback_records` is still a plain array per `api/schemas/analytics.py:45`). Handle `403` gracefully for non-admin keys. |
| 15 | `retrainModelBtn` (`814-819`) | `POST /api/model/retrain` expecting synchronous `{newly_incorporated, model_stats}` | `POST /api/v1/model/retrain` -> `202 JobResponse` (`api/routers/surveys.py:66-76`) + poll `GET /api/v1/jobs/{job_id}` (`api/routers/jobs.py:39-50`) | `model:retrain` + `jobs:read` (`admin` only) | **BREAKING:** Disable button during job, capture `job.job_id` from `202`, poll `GET /api/v1/jobs/${encodeURIComponent(job_id)}` every ~250ms (max ~120 attempts) until `status === "succeeded"` or `"failed"`, then read `job.result.newly_incorporated` & `job.result.model_stats.cv_accuracy`, call `loadAnalytics()`, and re-enable button in `finally`. |
| 16 | `refreshBadges()` (`821-839`) | `GET /api/analytics` | `GET /api/v1/analytics` with `403` fallback to `GET /api/v1/handoffs?status=pending&limit=1` + `GET /api/v1/proactive/alerts?limit=1` | `analytics:read` (`admin`) / `handoffs:read` + `proactive:read` (`agent`) | `GET /api/v1/analytics` is `admin`-only (`403` for `agent`). Falling back to `PaginatedResponse.total` from `/handoffs?status=pending&limit=1` and `/proactive/alerts?limit=1` keeps header badges working for `agent` keys too. |
| 17 | `thresholdSlider` `change` (`854-861`) | `POST /api/settings/threshold` | `PATCH /api/v1/settings` (`api/routers/settings.py:82-100`) | `settings:write` (`admin` only) | Use canonical `PATCH /api/v1/settings` (`SettingsUpdateRequest` -> `SettingsResponse` with `confidence_threshold`, `enable_demo_endpoints`). Wrap in `try/catch`, sync initial value from `GET /api/v1/health` (public) on `init()`, and sync `#resetDemoBtn` disabled state from `GET /api/v1/settings` when admin. |
| 18 | `resetDemoBtn` (`863-872`) | `POST /api/demo/reset` | `POST /api/v1/demo/reset` (`api/routers/settings.py:127-145`) | `demo:reset` (`admin` + `ENABLE_DEMO_ENDPOINTS=true`) | Response `{status, customers}` unchanged. **Bug fix:** wrap in `try/catch` so `403` (`"Demo endpoints are disabled"` or non-admin) displays error toast cleanly. |
| 19 | `connectSSE()` (`883-921`) | `new EventSource("/api/stream")` | `fetch("/api/v1/stream", { headers: { "X-API-Key": ... }, signal })` (`api/routers/stream.py:16-35`) | `stream:read` (`customer` scoped, `agent`, `admin`) | **CRITICAL:** Replace `EventSource` with `fetch` + `ReadableStream` SSE frame parser (details below). |
| 20 | `chat_message` SSE listener (`893`) | `GET /api/conversations/${state.activeConversationId}` | `GET /api/v1/conversations/${encodeURIComponent(state.activeConversationId)}` | `conversations:read` | Wrap in `try/catch` inside SSE callback. |

### API Key Authentication & `fetch` + `ReadableStream` SSE Pattern

1. **API key UI & storage (`templates/index.html`, `static/styles.css`, `static/app.js`):**
   - Add a compact API key control group in `.topbar-controls` (`templates/index.html:36-67`):
     - `<input id="apiKeyInput" type="password" class="text-input api-key-input" placeholder="API Key (rai_...)" autocomplete="off" aria-label="API Key" />`
     - `<button id="saveApiKeyBtn" type="button" class="btn secondary small">Connect</button>`
     - `<button id="clearApiKeyBtn" type="button" class="btn secondary small">Clear</button>`
   - Persist key in `localStorage` under `"resolveai-api-key"`. **Never** embed any hardcoded API key or bootstrap secret in `templates/index.html` or `static/app.js`.
   - On page `init()`:
     - Always fetch public `GET /api/v1/health` (no auth required per `api/routers/health.py:19-23`) to synchronize `confidence_threshold` UI immediately.
     - Only call authenticated endpoints (`loadCustomers()`, `refreshBadges()`, `connectSSE()`) if `getApiKey()` is non-empty; otherwise set `#sseStatusPill` to `"API Key Needed"` (`warning`) and show an inline prompt/toast without triggering `401` storms.
     - When `saveApiKeyBtn` is clicked (or Enter pressed in `#apiKeyInput`), store trimmed key in `localStorage`, abort existing SSE stream, call `bootstrapAuthenticatedDashboard()` (`loadCustomers`, `refreshBadges`, `syncAdminSettings`, `connectSSE`).
     - When `clearApiKeyBtn` is clicked, remove key from `localStorage`, abort SSE, reset customer/chat/handoff/alert views, and set `#sseStatusPill` to `"Disconnected"` / `"API Key Needed"`.
2. **Why `fetch` + `ReadableStream` replaces `EventSource`:**
   - Standard browser `EventSource` API (`new EventSource(url)`) provides no `headers` option and cannot send `X-API-Key` or `Authorization: Bearer <key>`.
   - `api/security.py:79-100` accepts only `APIKeyHeader(name="X-API-Key")` and `HTTPBearer` (no query-string auth, which would expose secrets in URLs/logs).
   - `fetch("/api/v1/stream", { headers: { "X-API-Key": key, Accept: "text/event-stream" }, signal: sseAbortController.signal })` sends `X-API-Key` safely, checks `res.status === 401 || res.status === 403` to halt reconnect loops on auth failures, reads UTF-8 chunks with `res.body.getReader()` + `TextDecoder`, splits complete SSE frames on `\n\n` (after `\r\n` normalization), ignores `: keepalive` comments, extracts `event:` and `data:` lines, and reconnects with backoff (`setTimeout`) on non-abort network interruptions.
3. **Security test flip in `tests/test_security.py:885-908`:**
   - `tests/test_security.py:907` currently asserts `self.assertNotIn("/api/v1/", js)` (`[VERIFIED: tests/test_security.py:907]`).
   - Phase 5 must update `test_sec06_static_xss_remediation_and_delegated_listeners` (and add UI consumer tests) to assert:
     - `self.assertIn("/api/v1/", js)` and zero legacy unversioned `"/api/` calls (`re.search(r'["\x60]/api/(?!v1/)', js)` is `None`).
     - `self.assertNotIn("new EventSource", js)` and presence of `X-API-Key` + `getReader` (`ReadableStream`) + `/api/v1/jobs/` polling + `data.items` pagination + `error` envelope extraction.
     - Zero inline `on*=` attributes in `templates/index.html` and `static/app.js` and zero embedded `rai_` key literals in `templates/index.html` or `static/app.js`.

## `TEST-01` Comprehensive API & UI Consumer Test Audit

### Inventory of Existing 49 Tests

| File | Test Count | Scope Covered | Source Verification |
|------|------------|---------------|---------------------|
| `tests/test_chatbot.py` | 9 | 9 core domain flows on FastAPI `TestClient` (`/api/v1/chat`, handoff claim/reply, proactive scan + retry, `es`/`fr`/`hi`/`bn`, survey + `202` job polling, sentiment, PII masking, threshold + `EventBus` + demo reset) | `[VERIFIED: tests/test_chatbot.py:26-276]` |
| `tests/test_api_v1.py` | 8 | OpenAPI 3.1 + `/docs` + `/redoc`, `ErrorEnvelope` (`404`, `422`, `400`, `500`), `X-Request-ID`, CORS, `413` payload limit, `PaginatedResponse` across collections, UI toggle (via `patch.object`) + `/api/v1/stream`, already-escalated turn schema | `[VERIFIED: tests/test_api_v1.py:24-369]` |
| `tests/test_security.py` | 10 | `SEC-01` auth headers/`401` + keys CRUD/revocation + bootstrap idempotency; `SEC-02` 20-route + Phase 3 + Phase 4 RBAC matrices; `SEC-03` IDOR + SSE isolation; `SEC-04` PII masking across all 4 paths; `SEC-05` rate limiting + demo gating; `SEC-06` static XSS check | `[VERIFIED: tests/test_security.py:26-908]` |
| `tests/test_data_integrity.py` | 13 | `DATA-01` WAL/PRAGMAs/17+ indexes, brownfield dedup, nested savepoints, mid-orchestration rollback, concurrent writes; `DATA-02` customer/record CRUD + cascade; `DATA-03` KB/workflow CRUD + live RAG + empty KB; `DATA-04` settings persistence across restart; `DATA-05` survey `409`, handoff `409`, `ORD-0987` boundary match, workflow idempotency, 7-language escalated follow-up | `[VERIFIED: tests/test_data_integrity.py:26-769]` |
| `tests/test_realtime_webhooks.py` | 9 | `RT-01` async `EventBus` fanout/overflow/cleanup + HTTP stream isolation; `RT-02` `202` retrain + polling + pagination + job failure + concurrent `IntentClassifier.predict()` during `train()`; `RT-03` webhook CRUD/secret redaction/SSRF/no-redirect/HMAC-SHA256 + 5xx retry + all 4 event triggers | `[VERIFIED: tests/test_realtime_webhooks.py:34-746]` |

**Baseline Verified:** `python -m unittest discover -s tests -v` -> `Ran 49 tests in 55.767s` (`OK`).

### Remaining Uncovered Gaps (`TEST-01` & `.planning/codebase/TESTING.md`)

1. **UI Consumer & Toggle Gaps (`UI-01`, `UI-02`):**
   - `create_app(..., serve_web_ui=False)` constructor arg tested directly (no `SETTINGS` monkeypatch), asserting `404 NOT_FOUND` `ErrorEnvelope` on BOTH `GET /` and `GET /static/app.js`, while `/api/v1/health`, `/docs`, `/redoc`, and `/openapi.json` return `200`.
   - `GET /` SSR threshold check: persisted `confidence_threshold` in SQLite (`PATCH /api/v1/settings` -> restart `create_app(confidence_threshold=None)`) renders updated threshold in `GET /` HTML (`templates/index.html`).
   - `templates/index.html` & `static/app.js` consumer contract tests: API key input + Connect/Clear buttons present, zero hardcoded `rai_` secrets, zero inline `on*=` attributes, `/api/v1/*` routes only, `PaginatedResponse` `.items`, `POST /api/v1/model/retrain` + `/api/v1/jobs/` polling, `PATCH /api/v1/settings`, `ErrorEnvelope` extraction, `fetch` + `ReadableStream` SSE (`no EventSource`), plus `node --check static/app.js` syntax check when `node` is on PATH.
2. **API Query Filtering & Negative Validation Edge Cases (`.planning/codebase/TESTING.md:83-94`):**
   - Collection query filters: `GET /api/v1/handoffs?status=pending|claimed|resolved`, `GET /api/v1/proactive/alerts?customer_id=CUST-102`, `GET /api/v1/kb/docs?industry=telecom`, `GET /api/v1/jobs?status=succeeded`.
   - Validation / error edge cases: non-object JSON payload (`["array"]` or `"scalar"`) to `POST /api/v1/chat` -> `422 ErrorEnvelope`; unknown `customer_id` on `POST /api/v1/chat` -> `404 ENTITY_NOT_FOUND`; unknown `conversation_id` on `POST /api/v1/surveys` -> `404`; `csat_score` clamping (`0 -> 1`, `10 -> 5`) and low-CSAT non-feedback branch (`csat_score=2, resolved_confirmed=False` without `corrected_intent` -> `feedback_recorded is None`); unknown `handoff_id` on `POST /api/v1/handoffs/{id}/reply` -> `404` and blank `reply_text` -> `422`.
3. **Domain Workflows, Multilingual (`de`/`pt`), PII & External LLM Paths (`.planning/codebase/TESTING.md:99-104`):**
   - Untested autonomous workflows in `services/workflow_engine.py`:
     - `sim_activation` (`CUST-201`, status -> `ESIM_PROVISIONED`, `LPA:1$esim.bharattel.in$` token)
     - `duplicate_charge_dispute` (`CUST-301`, status -> `PROVISIONAL_CREDIT_ISSUED`, `REVERSED_DUPLICATE`)
     - `card_freeze_replacement` (`CUST-301`, status -> `CARD_FROZEN_REPLACED`, `replacement_last4 == "9104"`)
     - `insurance_claim_status` (`CUST-301`, `CLM-8820` status summary)
     - Plus `legal_executive_escalation` / unknown intent `WorkflowEngine.execute()` fallback (`resolved=False`).
   - End-to-end `POST /api/v1/chat` for German (`de`) and Portuguese (`pt`) (`detect_language` + localized autonomous reply).
   - Untested PII patterns in `ml/pii_guard.py:13, 20`: plain 12-digit Aadhaar (`_AADHAAR_PLAIN_RE`) and `PIN/CVV` (`_SECRET_PIN_RE`: `cvv`, `mpin`, `upi pin`), verifying INR `₹` amounts remain unredacted.
   - `ResponseAdapter` external LLM path (`ml/llm_adapter.py:15-29, 60-79`): mock `google.genai.Client` (`use_external_llm=True` + `gemini_api_key="test-key"`) verifying `active_backend == f"fine_tuned_llm:{SETTINGS.fine_tuned_model_id}"` and refined text return, plus exception fallback returning the local NLG draft.

## Architecture Patterns

### System Architecture Diagram

```
  [Browser User]
        │  enters API key -> localStorage("resolveai-api-key")
        ▼
  [templates/index.html + static/app.js]  ◄── (disabled 404 when SERVE_WEB_UI=false)
        │
        ├── Public GET /api/v1/health (syncs confidence_threshold before auth)
        ├── REST fetch("/api/v1/*", headers: {"X-API-Key": key})
        │     ├── Collections -> read data.items (PaginatedResponse)
        │     ├── Retrain     -> POST /api/v1/model/retrain (202) -> poll GET /api/v1/jobs/{job_id}
        │     └── Errors      -> parse data.error.message (ErrorEnvelope)
        └── SSE  fetch("/api/v1/stream", headers: {"X-API-Key": key}, signal)
                   └── ReadableStream.getReader() -> TextDecoder -> "\n\n" frame parser
        │
        ▼
  [FastAPI create_app(serve_web_ui=...)]
        ├── Middlewares: CORSMiddleware -> RequestContextMiddleware -> PayloadLimitMiddleware
        ├── /api/v1/* routers (Security + RBAC + RateLimiter + ErrorEnvelope handlers)
        └── (if serve_web_ui) -> UI Router (GET /) + StaticFiles (/static) [excluded from OpenAPI]
```

### Pattern 1: Unified `apiFetch` Helper with `ErrorEnvelope` and Header Merging
**What:** Centralize `X-API-Key` injection, `localStorage` lookup, header merging, safe JSON parsing, and `ErrorEnvelope` error extraction in `static/app.js`.
**When to use:** All REST calls in `static/app.js` (except the streaming `fetch` in `connectSSE`, which shares `getApiKey()`).
**Example:**
```javascript
// Source: api/errors.py:130-139 & api/security.py:79-100
const API_KEY_STORAGE = "resolveai-api-key";

function getApiKey() {
  return (localStorage.getItem(API_KEY_STORAGE) || "").trim();
}

async function api(url, options = {}) {
  const apiKey = getApiKey();
  const headers = {
    "Content-Type": "application/json",
    ...(apiKey ? { "X-API-Key": apiKey } : {}),
    ...(options.headers || {}),
  };
  const res = await fetch(url, { ...options, headers });
  const rawText = await res.text();
  let data = null;
  if (rawText) {
    try {
      data = JSON.parse(rawText);
    } catch (_) {
      data = null;
    }
  }
  if (!res.ok) {
    const message =
      data?.error?.message ||
      (typeof data?.detail === "string" ? data.detail : null) ||
      data?.message ||
      `API request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    err.code = data?.error?.code || null;
    err.requestId = data?.error?.request_id || res.headers.get("x-request-id") || null;
    throw err;
  }
  return data;
}
```

### Pattern 2: Authenticated SSE over `fetch` + `ReadableStream`
**What:** Replace `new EventSource("/api/stream")` with an `AbortController`-managed `fetch("/api/v1/stream")` reader loop that handles `event:` / `data:` / `: keepalive` frames and halts reconnects on `401`/`403`.
**When to use:** Browser clients authenticating via `X-API-Key` header against `GET /api/v1/stream` (`services/event_bus.py:116-132`).
**Example:**
```javascript
// Source: services/event_bus.py:116-132 & api/routers/stream.py:16-35
let sseController = null;
let sseReconnectTimer = null;

function disconnectSSE() {
  if (sseReconnectTimer) {
    clearTimeout(sseReconnectTimer);
    sseReconnectTimer = null;
  }
  if (sseController) {
    sseController.abort();
    sseController = null;
  }
}

async function connectSSE() {
  disconnectSSE();
  const apiKey = getApiKey();
  if (!apiKey) {
    setSSEStatus("API Key Needed", "warning");
    return;
  }
  const controller = new AbortController();
  sseController = controller;
  try {
    const res = await fetch("/api/v1/stream", {
      headers: { "X-API-Key": apiKey, Accept: "text/event-stream" },
      signal: controller.signal,
    });
    if (!res.ok || !res.body) {
      if (res.status === 401 || res.status === 403) {
        setSSEStatus("SSE Auth Error", "danger");
        return; // Do not spin-reconnect with bad credentials
      }
      throw new Error(`SSE HTTP ${res.status}`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r\n", "\n");
      let sepIdx = buffer.indexOf("\n\n");
      while (sepIdx !== -1) {
        const rawFrame = buffer.slice(0, sepIdx);
        buffer = buffer.slice(sepIdx + 2);
        dispatchSSEFrame(rawFrame);
        sepIdx = buffer.indexOf("\n\n");
      }
    }
    if (!controller.signal.aborted) {
      scheduleSSEReconnect();
    }
  } catch (err) {
    if (err.name !== "AbortError" && !controller.signal.aborted) {
      scheduleSSEReconnect();
    }
  }
}
```

### Pattern 3: Async `202` Retrain Job Polling
**What:** Submit `POST /api/v1/model/retrain`, receive `202 JobResponse`, and poll `GET /api/v1/jobs/{job_id}` until terminal state (`succeeded` or `failed`).
**When to use:** `#retrainModelBtn` click handler (`api/routers/surveys.py:66-76`, `api/routers/jobs.py:39-50`, `api/schemas/jobs.py:10-21`).
**Example:**
```javascript
// Source: api/schemas/jobs.py:10-21 & api/routers/jobs.py:39-50
async function pollJobUntilDone(jobId, intervalMs = 250, maxAttempts = 120) {
  for (let i = 0; i < maxAttempts; i++) {
    const job = await api(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
    if (job.status === "succeeded" || job.status === "failed") {
      return job;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error("Retraining job timed out while polling status");
}
```

### Anti-Patterns to Avoid
- **Putting API keys in SSE query strings (`?api_key=...`):** Weakens backend security, leaks secrets in logs/history, and fails against `api/security.py:92-104` which reads headers only.
- **Hardcoding bootstrap API keys into `templates/index.html` or `static/app.js`:** Exposes admin credentials to any unauthenticated `GET /` visitor when `SERVE_WEB_UI=true`.
- **Using `innerHTML` with raw server text or inline `on*=` attributes:** Preserves XSS risk; continue using `escapeHtml()` and `data-action` event delegation (`SEC-06`).
- **Calling `SETTINGS.serve_web_ui = False` or `patch.object(SETTINGS, ...)` in tests:** Use an explicit `create_app(..., serve_web_ui=False)` parameter instead.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Error message serialization | Per-endpoint HTTP error parsing | `ErrorEnvelope` (`data.error.message`) in `api()` helper | Uniform across 400/401/403/404/409/413/422/429/500 (`api/errors.py:123-231`) |
| HTML escaping / event dispatch | Custom regex sanitizers or inline `onclick` | Existing `escapeHtml()` + `data-action` delegation (`static/app.js:22-29, 924-947`) | Already verified by `SEC-06` tests |
| Browser automation setup | Installing Playwright/Selenium just for DOM checks | `unittest` HTML/JS contract tests + `TestClient` + optional `node --check` | Zero external browser binary dependencies in CI/local Windows env |

## Common Pitfalls

### Pitfall 1: Customer-Scoped API Key Breaking `loadCustomers()` and `refreshBadges()`
**What goes wrong:** `GET /api/v1/customers` requires `allowed_roles=("agent", "admin")` (`api/routers/customers.py:34-36`), and `GET /api/v1/analytics` requires `analytics:read` (`admin` only, `api/security.py:54`). If a user enters a `customer` or `agent` API key in the dashboard, unguarded calls in `init()` throw `403` and break initial load.
**Why it happens:** The dashboard was originally built when all endpoints were unauthenticated.
**How to avoid:** In `loadCustomers()`, catch `err.status === 403` and display a customer-ID prompt/manual input (or default to `CUST-101` lookup via `GET /api/v1/customers/{id}`), and in `refreshBadges()` fall back from `GET /api/v1/analytics` (`403`) to `total` counts from `GET /api/v1/handoffs?status=pending&limit=1` and `GET /api/v1/proactive/alerts?limit=1`.
**Warning signs:** Console uncaught rejections or blank UI when testing with an `agent` or `customer` key.

### Pitfall 2: Unhandled Promise Rejections on `409 Conflict` / `403 Forbidden` Button Clicks
**What goes wrong:** `claimHandoffBtn` (`static/app.js:643`), `sendHumanReply` (`655`), `scanProactiveBtn` (`715`), `thresholdSlider` `change` (`854`), and `resetDemoBtn` (`863`) currently `await api(...)` without `try/catch`. Clicking Claim/Reply on a resolved ticket (`409`), Reset Demo when `ENABLE_DEMO_ENDPOINTS=false` (`403`), or Scan as a customer (`403`) fails silently with an unhandled promise rejection.
**Why it happens:** Phase 3 added `409` state machine enforcement (`DATA-05`) and Phase 2 added `403` RBAC (`SEC-02`/`SEC-05`).
**How to avoid:** Wrap every async UI action and SSE callback in `try/catch`, showing `showToast(err.message, "error")` and restoring disabled button / slider states in `finally`.

### Pitfall 3: Stale SSR `confidence_threshold` on `GET /`
**What goes wrong:** `api/routers/ui.py:22` renders `SETTINGS.confidence_threshold` instead of the DB-persisted threshold in `system_settings`.
**Why it happens:** `create_app()` loads persisted threshold into `orchestrator.scorer.threshold` (`api/app.py:62-71`), leaving `SETTINGS.confidence_threshold` untouched.
**How to avoid:** Pass `request.app.state.orchestrator.scorer.threshold` into `templates/index.html` and also call public `GET /api/v1/health` in `init()` to sync the slider & threshold marker.

### Pitfall 4: SSE `\r\n` Line Endings or Split Multi-Chunk Frames
**What goes wrong:** Chunked HTTP streams can split an SSE frame mid-JSON or emit `\r\n\r\n` boundaries depending on proxy/server buffering.
**Why it happens:** `ReadableStream.getReader()` delivers arbitrary byte boundaries.
**How to avoid:** Decode with `{ stream: true }`, normalize `\r\n` to `\n`, buffer across chunks, split strictly on `\n\n`, and concatenate multiple `data:` lines per SSE spec before `JSON.parse`.

### Pitfall 5: `tests/test_chatbot.py` / New Tests Overwriting Repo Model Artifacts
**What goes wrong:** `create_app()` defaults `model_path` to `MODELS_DIR / "intent_pipeline.joblib"` (`api/app.py:80`) if omitted, causing retrain tests to overwrite repo artifacts.
**Why it happens:** Documented in `.planning/codebase/TESTING.md:63`.
**How to avoid:** Every new test class calling `create_app(...)` must pass `db_path=str(self.tmp_dir / "...")` and `model_path=str(self.tmp_dir / "intent_pipeline.joblib")`.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Application & `unittest` suite | ✓ | `3.13.5` | — |
| FastAPI / `TestClient` / `httpx` | API & test suite | ✓ | Installed in Python `3.13.5` | — |
| Node.js | Optional `node --check static/app.js` syntax gate | ✓ | `v26.15.0` | Skip JS syntax subprocess if `shutil.which("node")` is `None` |
| Git | Commits & history | ✓ | `2.56.1.windows.2` | — |

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | Python `unittest` (`3.13.5`) + FastAPI `TestClient` |
| Config file | none — discovery via `-s tests` |
| Quick run command | `python -m unittest tests.test_api_v1 tests.test_security -v` |
| Full suite command | `python -m unittest discover -s tests -v` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| `UI-01` | `create_app(serve_web_ui=True/False)` serves `/` & `/static/app.js` when enabled, returns `404 NOT_FOUND` `ErrorEnvelope` on both when disabled while keeping `/api/v1/*` and `/docs` active | integration | `python -m unittest tests.test_api_v1 -v` | ✅ Expand `tests/test_api_v1.py` |
| `UI-02` | `templates/index.html` renders persisted threshold + API key controls; `static/app.js` uses `/api/v1/*` only, `X-API-Key`, `PaginatedResponse.items`, `202` `/api/v1/jobs/` polling, `ErrorEnvelope`, `fetch` + `ReadableStream` SSE (no `EventSource`), safe `data-*` delegation, zero inline `on*=` or embedded secrets, valid JS syntax | static + integration | `python -m unittest tests.test_security tests.test_ui_consumer -v` | ✅ Update `tests/test_security.py` + ❌ New `tests/test_ui_consumer.py` |
| `TEST-01` | Query filters, negative `404`/`422`/clamping/non-object JSON edges, 4 remaining workflows + fallback, `de`/`pt` e2e chat, plain Aadhaar + `PIN/CVV` PII patterns, mocked `ResponseAdapter` external LLM + fallback | unit + integration | `python -m unittest discover -s tests -v` | ✅ Expand `tests/test_chatbot.py` / `tests/test_api_v1.py` or add `tests/test_domain_coverage.py` |

### Sampling Rate
- **Per task commit:** `python -m unittest tests.test_api_v1 tests.test_security tests.test_ui_consumer -v`
- **Per wave merge:** `python -m unittest discover -s tests -v`
- **Phase gate:** Full suite (`55+` tests, 0 failures/skips) green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_ui_consumer.py` (or dedicated UI consumer test methods in `tests/test_api_v1.py` / `tests/test_security.py`) — covers `UI-01`, `UI-02` DOM/JS contracts, persisted SSR threshold, and `node --check static/app.js`.
- [ ] `tests/test_domain_coverage.py` (or expansions in `tests/test_chatbot.py` / `tests/test_api_v1.py`) — covers remaining `TESTING.md` gaps (query filters, validation/clamping edges, 4 workflows + fallback, `de`/`pt` chat, plain Aadhaar & PIN/CVV PII, mocked `google.genai.Client`).

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | User-supplied `X-API-Key` stored in browser `localStorage`, sent via HTTP header (`fetch` REST + `fetch` SSE); never hardcoded in templates/JS or passed in URL query strings (`api/security.py:79-104`). |
| V3 Session Management | no | Stateless per-request API key auth; no cookies or server sessions. |
| V4 Access Control | yes | Backend `require_scope(...)` and `assert_customer_access(...)` enforce RBAC & tenant isolation; UI gracefully handles `403 FORBIDDEN` across `customer`/`agent`/`admin` keys. |
| V5 Input Validation | yes | Pydantic v2 schemas (`api/schemas/*`) + `escapeHtml()` and `data-*` event delegation (`static/app.js:22-29, 924-947`) preventing DOM XSS. |
| V6 Cryptography | no | No browser crypto; key hashing (`api/security.py`) and webhook HMAC (`services/webhook_service.py`) already verified in Phases 2 & 4. |

### Known Threat Patterns for FastAPI + Vanilla JS Consumer

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| API key leakage in URLs/logs/HTML | Information Disclosure | Never use `EventSource("/api/v1/stream?api_key=...")` or inject bootstrap keys in `index.html`; use `fetch` `X-API-Key` headers only. |
| Stored/Reflected DOM XSS | Tampering / Elevation | Use `escapeHtml()` on all interpolated fields and `data-action` + `addEventListener` (`SEC-06`), verified by regex assertion in `tests/test_security.py`. |
| Unauthenticated SSE reconnect storm | Denial of Service | Stop SSE reconnect loop immediately when `fetch("/api/v1/stream")` returns `401` or `403`. |

## Sources

### Primary (HIGH confidence)
- In-repo configuration & entrypoint: `config.py:1-114`, `.env.example:1-43`, `app.py:1-19`, `api/app.py:1-150`, `api/routers/ui.py:1-25`
- In-repo routers & schemas: `api/routers/{__init__,analytics,chat,customers,handoffs,health,jobs,keys,proactive,settings,stream,surveys,webhooks}.py`, `api/schemas/{common,chat,customers,handoffs,health,jobs,proactive,analytics,settings,surveys}.py`
- In-repo security & errors: `api/security.py:1-136`, `api/errors.py:1-231`, `api/middleware.py:1-159`
- In-repo frontend assets: `templates/index.html:1-441`, `static/app.js:1-958`, `static/styles.css:1-1537`
- In-repo ML/services & test suite: `services/{chatbot_orchestrator,event_bus,job_service,survey_feedback,workflow_engine}.py`, `ml/{language,llm_adapter,pii_guard}.py`, `tests/{test_chatbot,test_api_v1,test_security,test_data_integrity,test_realtime_webhooks}.py`, `.planning/codebase/TESTING.md`

### Secondary (MEDIUM confidence)
- MDN / WHATWG Fetch + Server-Sent Events behavior: standard browser `EventSource` does not support custom request headers (`X-API-Key`); `fetch()` + `ReadableStream.getReader()` is the standard header-authenticated SSE consumer pattern. `[ASSUMED]`

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Browser `EventSource` lacks custom HTTP header support (`X-API-Key`), whereas `fetch` + `ReadableStream` works across modern browsers | Summary, UI-02, Secondary Sources | Negligible; standard WHATWG specification behavior, and backend `api/security.py` explicitly requires `X-API-Key` or `Authorization: Bearer` headers. |

## Open Questions

None — all backend `/api/v1/*` contracts, security rules, frontend touchpoints, and test gaps are verified directly from the workspace codebase.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — verified against `requirements.txt`, Python `3.13.5`, and `Node v26.15.0`
- UI-01 & UI-02 migration: HIGH — every endpoint, schema, and `static/app.js` line audited directly
- TEST-01 coverage gaps: HIGH — all 49 existing tests executed (`OK`) and mapped against `.planning/codebase/TESTING.md`

**Research date:** 2026-12-19
**Valid until:** 2027-01-18 (stable local codebase & FastAPI stack)
