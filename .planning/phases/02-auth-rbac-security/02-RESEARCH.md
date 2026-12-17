# Phase 2: API Key Auth, RBAC Scopes & Security Hardening - Research

**Researched:** 2026-12-17
**Domain:** Python 3.13 / FastAPI 0.168.2 Security / SQLite API Key Auth / RBAC & Ownership / PII Redaction / Rate Limiting / DOM XSS Remediation
**Confidence:** HIGH (all target files, line numbers, schemas, and installed runtime versions verified directly in this session; FastAPI security dependency signatures inspected directly from installed `fastapi 0.168.2`)

## Summary

Phase 2 secures the FastAPI `/api/v1` surface built in Phase 1 (`17` existing routes across 9 routers in `api/routers/__init__.py` plus 3 new `/api/v1/keys` routes) using SQLite-backed API key authentication (`SEC-01`), role-based scope enforcement (`customer`, `agent`, `admin`) with strict resource ownership checks (`SEC-02`, `SEC-03`), consistent PII masking across all scoring/workflow/reply/survey paths (`SEC-04`), dependency-free in-memory rate limiting and demo reset gating (`SEC-05`), and `data-*` delegated click/keydown handlers replacing inline `onclick`/`onkeydown` XSS vectors in `static/app.js` (`SEC-06`).

Auditing the codebase uncovered six concrete implementation details that must drive the plan:
1. **`SupportDatabase.reset_demo_data()` deletes all `customers` rows (`db/database.py:213-225`):** An `api_keys.customer_id` column must **not** declare `FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE` or `ON DELETE SET NULL`, otherwise `POST /api/v1/demo/reset` would destroy or unbind customer-scoped API keys. Validate `customer_id` in application code when issuing a customer-scoped key instead.
2. **Cross-customer conversation IDOR in `ChatbotOrchestrator.handle_message` (`services/chatbot_orchestrator.py:47-61`):** Currently `conv = self.db.get_conversation(conversation_id) if conversation_id else None` never checks `conv["customer_id"] != customer_id` and silently creates a brand-new conversation if an unknown `conversation_id` is passed. Both `ChatbotOrchestrator.handle_message` and `GET /api/v1/conversations/{conversation_id}` / `POST /api/v1/surveys` must enforce `conv["customer_id"] == expected_customer_id`.
3. **Four unredacted PII paths (`SEC-04`):** `ChatbotOrchestrator.handle_message` runs `mask_pii(message_text)` (`services/chatbot_orchestrator.py:64-65`), yet passes raw `message_text` to `self.scorer.score(user_text=message_text, ...)` (`line 164`) and `self.workflows.execute(..., user_text=message_text)` (`line 220`). In addition, `HandoffService.send_agent_reply` (`services/handoff_service.py:117-124`) and `SurveyFeedbackService.submit_survey` (`services/survey_feedback.py:32-38`) persist `reply_text` and `comment` without calling `mask_pii`. Verified directly in Python that `mask_pii` is idempotent and preserves `ORD-1002`, `₹2,50,000`, and card last-4 digits (`XXXX-XXXX-XXXX-4821`).
4. **Rate limiter state must live on `app.state`:** `tests/test_chatbot.py` and `tests/test_api_v1.py` instantiate fresh `create_app()` instances in every `setUp()`, all arriving from `client_ip = "testclient"`. An `InMemoryRateLimiter` attached to `app.state.rate_limiter` prevents cross-test contamination and makes `429 TOO_MANY_REQUESTS` directly testable via per-app limits.
5. **Dual inline XSS handlers in `static/app.js`:** `static/app.js` has inline `onclick` at lines `182`, `222`, `574`, and `706` **and** an inline `onkeydown` at line `574`, while `escapeHtml` (`lines 22-27`) omits `"` and `'` escaping. Phase 2 fixes only the XSS attributes and `escapeHtml` in `static/app.js`, leaving `/api/*` -> `/api/v1/*` migration for Phase 5 (`UI-02`).

**Primary recommendation:** Implement all Phase 2 security controls using Python stdlib (`secrets`, `hashlib`, `hmac`, `threading`, `time`, `collections`) and FastAPI's built-in `APIKeyHeader(auto_error=False)` + `HTTPBearer(auto_error=False)` `Security` dependencies, storing SHA-256/HMAC-SHA256 key hashes in `api_keys`, enforcing scopes and `customer_id` ownership in `api/security.py`, attaching a thread-safe sliding-window `InMemoryRateLimiter` to `app.state`, fixing all four `mask_pii()` gaps, and converting `static/app.js` inline handlers to `data-*` event delegation.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SEC-01 | Implement API Key authentication (`X-API-Key` header or `Authorization: Bearer <key>`) stored hashed in SQLite (`api_keys` table) with bootstrap admin/demo key seeding via env/CLI. | `api_keys` schema + `SupportDatabase` key CRUD, `secrets.token_urlsafe(32)` + SHA-256/HMAC-SHA256 hashing + `hmac.compare_digest`, env bootstrap seeding (`BOOTSTRAP_ADMIN_API_KEY`, `BOOTSTRAP_AGENT_API_KEY`, `BOOTSTRAP_CUSTOMER_API_KEY`), `APIKeyHeader` + `HTTPBearer` (`auto_error=False`), `/api/v1/keys` admin endpoints. |
| SEC-02 | Enforce Role-Based Access Control scopes across endpoints (`customer`, `agent`, `admin`). | Exact 20-route RBAC matrix (`api/security.py`: `require_scope(...)` / `Role` + `Scope` mapping) covering all 17 existing `/api/v1/*` endpoints and 3 `/api/v1/keys` routes, plus customer-scoped `GET /api/v1/proactive/alerts` and `GET /api/v1/stream` filtering. |
| SEC-03 | Fix cross-customer conversation IDOR in `/api/v1/chat` and `/api/v1/conversations/{id}` by validating `conversation.customer_id == customer_id` and checking caller ownership/tenant scope. | `ChatbotOrchestrator.handle_message` ownership check (`conv["customer_id"] != customer_id` -> `PermissionError` -> `403 FORBIDDEN`) plus principal ownership checks across `/api/v1/chat`, `/api/v1/customers/{id}`, `/api/v1/conversations/{id}`, `/api/v1/surveys`, `/api/v1/proactive/alerts`, and `/api/v1/stream`. |
| SEC-04 | Apply `mask_pii()` consistently before `ResolutionConfidenceScorer`, `WorkflowEngine`, `HandoffService.send_agent_reply`, and `SurveyFeedbackService.submit_survey` persistence. | Replace `message_text` with `safe_text` at `services/chatbot_orchestrator.py:164,220`, apply `mask_pii()` in `services/handoff_service.py:send_agent_reply` and `services/survey_feedback.py:submit_survey` (verified idempotency + preservation of order IDs and INR amounts). |
| SEC-05 | Enforce per-key / per-IP rate limiting (especially on `/api/v1/chat` and `/api/v1/model/retrain`) and restrict `POST /api/v1/demo/reset` behind `ENABLE_DEMO_ENDPOINTS` + `admin` scope. | Thread-safe `InMemoryRateLimiter` on `app.state.rate_limiter` emitting `429 TOO_MANY_REQUESTS` in `ErrorEnvelope` with `Retry-After` header; `SETTINGS.enable_demo_endpoints` flag guarding `POST /api/v1/demo/reset` alongside `admin` scope. |
| SEC-06 | Fix `static/app.js` inline `onclick` XSS attribute injection by switching to `data-*` event delegation. | Harden `escapeHtml` (`"`/`'`) and replace inline `onclick`/`onkeydown` at `static/app.js:182,222,574,706` with `data-*` attributes and delegated `addEventListener` listeners without altering `/api/*` paths. |
</phase_requirements>

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| API key extraction, hashing verification, RBAC scope & ownership enforcement | API / Backend (`api/security.py`, `api/dependencies.py`) | Database (`db/database.py`) | FastAPI `Security(...)` dependencies authenticate callers, populate OpenAPI security schemes, and enforce route scopes and `principal.customer_id` checks before handlers run. |
| Key lifecycle persistence (`api_keys` table) & bootstrap seeding | Database (`db/database.py`) | Config (`config.py`) / API (`api/routers/keys.py`) | SQLite owns durable storage of hashed keys, active/revoked state, and `last_used_at`; `/api/v1/keys` exposes admin CRUD. |
| Rate limiting (`429 TOO_MANY_REQUESTS`) & demo endpoint gating | API / Backend (`api/rate_limit.py`, `api/routers/settings.py`) | Config (`config.py`) | Per-app `InMemoryRateLimiter` dependency checks `principal.key_id` or `client_ip` per route budget without buffering SSE responses. |
| Conversation ownership invariant & PII masking | Domain Services (`services/chatbot_orchestrator.py`, `services/handoff_service.py`, `services/survey_feedback.py`) | ML Guard (`ml/pii_guard.py`) | Domain services enforce `conversation.customer_id == customer_id` and redact PII regardless of whether invoked via HTTP or directly in Python tests. |
| Safe DOM rendering & delegated event handling | Browser / Client (`static/app.js`) | — | Browser JS owns `escapeHtml` quoting and delegated `data-*` click/keydown listeners; UI `/api/v1` migration stays in Phase 5. |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python stdlib (`secrets`, `hashlib`, `hmac`, `threading`, `time`, `collections`) | Python 3.13.5 `[VERIFIED: python --version]` | CSPRNG API key generation (`secrets.token_urlsafe(32)`), SHA-256 / HMAC-SHA256 hashing, constant-time digest comparison (`hmac.compare_digest`), thread-safe sliding-window rate limiter (`threading.Lock` + `deque`) | Zero new external dependencies, zero supply-chain surface, offline-install safe, and directly aligned with Milestone 1's single-process SQLite architecture. |
| `fastapi` (`fastapi.security`) | `0.168.2` installed `[VERIFIED: python -c]` (`>=0.115.6` in `requirements.txt:1`) | `Security`, `APIKeyHeader`, `HTTPBearer`, `HTTPAuthorizationCredentials` | Native FastAPI security dependencies populate OpenAPI 3.1 `components.securitySchemes` (`Authorize` button in `/docs`) while returning `None` under `auto_error=False` so `api/errors.py` emits uniform `ErrorEnvelope` responses. |
| `pydantic` | `2.13.4` installed `[VERIFIED: python -c]` (`>=2.10.0` in `requirements.txt:10`) | Request/response schemas for `/api/v1/keys` (`APIKeyCreateRequest`, `APIKeyCreateResponse`, `APIKeySummarySchema`) | Matches existing `api/schemas/*.py` conventions. |
| `sqlite3` | Python 3.13.5 stdlib | `api_keys` persistence and indexed hash lookup in `db/database.py` | Already used by `SupportDatabase` (`db/database.py:6`). |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `unittest` + `fastapi.testclient.TestClient` (`httpx 0.28.1`) | stdlib / `0.28.1` installed `[VERIFIED: python -c]` | Automated unit and HTTP contract testing (`tests/test_chatbot.py`, `tests/test_api_v1.py`, new security tests) | Project uses `unittest` exclusively (`pytest` is not installed `[VERIFIED: python -m pytest --version]`). |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Stdlib SHA-256 / HMAC-SHA256 + `secrets.token_urlsafe(32)` | `passlib` / `bcrypt` / `argon2-cffi` | Slow password KDFs (100ms+ per request) add unacceptable latency to every API call and SSE reconnect, and add new C/Rust dependencies when API keys already have 256 bits of CSPRNG entropy (`secrets.token_urlsafe(32)`). |
| Per-app stdlib `InMemoryRateLimiter` dependency | `slowapi` / `limits` / Redis | `slowapi` requires adding external packages, hooks into global Limiter instances that collide across `TestClient` apps, and does not natively support `principal.key_id` after FastAPI `Security` resolution. Note: in-memory limits are per-worker (sufficient for Milestone 1 single-process Uvicorn; swap to Redis when scaling beyond 1 worker). |
| FastAPI `Security` dependency for rate limiting | Pure ASGI rate-limit middleware | A dependency runs after `get_current_principal`, giving direct access to `principal.key_id` for per-key limits plus per-route budgets (`/chat`, `/model/retrain`), and avoids touching `StreamingResponse` chunks. (An optional lightweight IP pre-check or auth-failure throttle can still protect unauthenticated traffic.) |

**Installation:**
No new packages required; `requirements.txt` remains unchanged for Phase 2.

## Package Legitimacy Audit

> No new external packages are installed in Phase 2 (`SEC-01` through `SEC-06`). All authentication, hashing, constant-time comparison, rate limiting, and RBAC primitives use Python 3.13 stdlib (`secrets`, `hashlib`, `hmac`, `threading`, `time`, `collections`) and already-installed `fastapi` (`0.168.2`) / `pydantic` (`2.13.4`).

## Architecture Patterns

### System Architecture Diagram

```text
HTTP Request (X-API-Key or Authorization: Bearer <key>)
  │
  ▼
CORSMiddleware ─► RequestContextMiddleware (X-Request-ID) ─► PayloadLimitMiddleware (413)
  │
  ▼
Router / Endpoint Handler
  ├── Public: GET /api/v1/health ──────────────────────────────────────────────► HealthResponse (200)
  │     (IP rate-limit dependency -> 429 TOO_MANY_REQUESTS if exceeded)
  │
  └── Protected Routes (/api/v1/*)
        │
        ▼
      get_current_principal (APIKeyHeader + HTTPBearer, auto_error=False)
        │  ├─ Missing / invalid / inactive / revoked key ──► 401 UNAUTHORIZED (ErrorEnvelope + WWW-Authenticate)
        │  └─ Valid hash match (hmac.compare_digest) ──► Principal(key_id, role, scopes, customer_id)
        │
        ▼
      require_scope("...") + check_rate_limit(bucket)
        │  ├─ Scope missing ───────────────────────────────► 403 FORBIDDEN (ErrorEnvelope)
        │  ├─ Rate limit exceeded (key_id or client_ip) ───► 429 TOO_MANY_REQUESTS + Retry-After
        │  └─ Allowed ─────────────────────────────────────► Ownership Guard (if role == "customer")
        │                                                       ├─ customer_id mismatch ─► 403 FORBIDDEN
        │                                                       └─ Match / agent / admin
        ▼
      Domain Service Layer (mask_pii() before Scorer, WorkflowEngine, Agent Reply, Survey Comment)
        │  └─ ChatbotOrchestrator: conv["customer_id"] != customer_id ─► 403 FORBIDDEN (IDOR blocked)
        ▼
      SQLite (SupportDatabase: api_keys + customers/conversations/handoffs/alerts/surveys)
```

### Recommended Project Structure

```text
api/
├── app.py                  # Attach app.state.rate_limiter; seed bootstrap API keys on db init
├── dependencies.py         # Re-export or wrap get_db / auth / rate-limit dependencies
├── errors.py               # Add AuthenticationError (401), RateLimitExceededError (429), headers on DomainError
├── security.py             # Principal dataclass, ROLE_SCOPES, APIKeyHeader + HTTPBearer, require_scope, ownership helpers
├── rate_limit.py           # Thread-safe sliding-window InMemoryRateLimiter + FastAPI dependency factory
├── schemas/
│   └── keys.py             # APIKeyCreateRequest, APIKeyCreateResponse, APIKeySummarySchema, APIKeyRevokeResponse
└── routers/
    ├── __init__.py         # Mount keys_router; add 401/403/429 ErrorEnvelope responses to v1_router
    ├── keys.py             # POST/GET/DELETE /api/v1/keys (admin only)
    └── ...                 # Wire Security/Depends(require_scope(...)) and rate limits on existing routers
```

### Pattern 1: API Key Storage, Hashing & Dual-Header Auth (`SEC-01`)

**`api_keys` SQLite Schema (`db/database.py`):**
```sql
CREATE TABLE IF NOT EXISTS api_keys (
    key_id TEXT PRIMARY KEY,
    key_prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('customer', 'agent', 'admin')),
    scopes_json TEXT NOT NULL DEFAULT '[]',
    customer_id TEXT DEFAULT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_used_at TEXT DEFAULT NULL,
    revoked_at TEXT DEFAULT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_keys_customer ON api_keys(customer_id);
```
- **Why no `FOREIGN KEY (customer_id)`:** `SupportDatabase.reset_demo_data()` executes `DELETE FROM customer_records; DELETE FROM customers;` before re-inserting `SEED_CUSTOMERS` (`db/database.py:213-225`). A cascading FK on `api_keys.customer_id` would wipe or null out customer API keys on every demo reset. Instead, validate that `customer_id` exists in `customers` in Python inside `POST /api/v1/keys` (returning `404 ENTITY_NOT_FOUND` or `400 DOMAIN_VALIDATION_ERROR` if missing).
- **Key generation & hashing:**
  - Prefix format: `f"rai_{role[:3]}_{secrets.token_urlsafe(32)}"` (e.g., `rai_adm_...`, `rai_agt_...`, `rai_cus_...`), storing `key_prefix = raw_key[:14]` for safe display.
  - Hashing helper `hash_api_key(raw_key: str, pepper: str = "") -> str`:
    - If `pepper` (`SETTINGS.api_key_pepper`) is non-empty: `hmac.new(pepper.encode("utf-8"), raw_key.encode("utf-8"), hashlib.sha256).hexdigest()`.
    - Else: `hashlib.sha256(raw_key.encode("utf-8")).hexdigest()`.
  - Lookup: query `SELECT * FROM api_keys WHERE key_hash = ?` (indexed O(1) lookup), then explicitly verify `hmac.compare_digest(row["key_hash"], candidate_hash)` and `bool(row["is_active"]) and row["revoked_at"] is None`, and update `last_used_at = utc_now()`.
  - **Crucial rule on `API_KEY_PEPPER`:** Never auto-generate a random ephemeral `API_KEY_PEPPER` on startup when env var is unset—doing so would invalidate all persisted SQLite keys across process restarts. Leave `API_KEY_PEPPER` empty by default (256-bit `secrets.token_urlsafe(32)` is already brute-force infeasible) and support `API_KEY_PEPPER` when operators provide a persistent secret.

**Bootstrap Seeding (`config.py` + `db/database.py` + `api/app.py`):**
- Add to `Settings` (`config.py`):
  - `api_key_pepper: str = os.getenv("API_KEY_PEPPER", "")`
  - `bootstrap_admin_api_key: str = os.getenv("BOOTSTRAP_ADMIN_API_KEY", "")`
  - `bootstrap_agent_api_key: str = os.getenv("BOOTSTRAP_AGENT_API_KEY", "")`
  - `bootstrap_customer_api_key: str = os.getenv("BOOTSTRAP_CUSTOMER_API_KEY", "")`
  - `bootstrap_customer_id: str = os.getenv("BOOTSTRAP_CUSTOMER_ID", "CUST-101")`
- Behavior in `SupportDatabase.ensure_bootstrap_keys(...)` (called from `create_app()` after `SupportDatabase` initialization, or via CLI `python -m db.seed_keys`):
  - If `BOOTSTRAP_ADMIN_API_KEY` / `BOOTSTRAP_AGENT_API_KEY` / `BOOTSTRAP_CUSTOMER_API_KEY` env vars are set, upsert/seed them idempotently by `key_hash` (if not already present) with roles `admin`, `agent`, and `customer` (`customer_id=SETTINGS.bootstrap_customer_id`).
  - If `api_keys` has zero active admin keys and `BOOTSTRAP_ADMIN_API_KEY` is unset, auto-generate one admin key (`secrets.token_urlsafe(32)`), store only its hash, and log a single startup `WARNING` with the generated plaintext key once so local developers can copy it (avoid writing plaintext keys to DB or returning them from any endpoint).
  - Keep `SupportDatabase.create_api_key(..., raw_key: str | None = None)` available directly so tests can mint isolated `admin`, `agent`, and `customer` keys in `setUp()` without mutating process-wide `os.environ`.

**FastAPI `Security` & `401` vs `403` (`api/security.py`, `api/errors.py`):**
- Define both schemes with `auto_error=False` (`[VERIFIED: inspect.signature(APIKeyHeader.__init__)]`, `[VERIFIED: inspect.signature(HTTPBearer.__init__)]`):
  ```python
  api_key_header = APIKeyHeader(
      name="X-API-Key",
      scheme_name="ApiKeyAuth",
      auto_error=False,
      description="API key passed in the X-API-Key request header.",
  )
  bearer_scheme = HTTPBearer(
      scheme_name="BearerAuth",
      auto_error=False,
      description="API key passed as Authorization: Bearer <key>.",
  )
  ```
- Why `auto_error=False`: In FastAPI/Starlette, `HTTPBearer(auto_error=True)` raises `HTTPException(403, "Not authenticated")` or `401` via Starlette defaults instead of allowing fallback from `X-API-Key` to `Authorization: Bearer`. With `auto_error=False`, `get_current_principal` inspects `x_api_key or (bearer.credentials if bearer else None)`:
  - Missing header, empty token, unknown hash, inactive key, or revoked key -> raise `AuthenticationError("Invalid or missing API key")` (`401`, `code="UNAUTHORIZED"`, header `WWW-Authenticate: ApiKey, Bearer`).
  - Valid key lacking required role/scope or violating `customer_id` ownership -> raise `AuthorizationError(...)` (`403`, `code="FORBIDDEN"`).
- Extend `DomainError` (`api/errors.py:27-43`) to accept `headers: dict[str, str] | None = None` and pass `headers=exc.headers` in `handle_domain_error` (`api/errors.py:90-98`) so both `AuthenticationError` (`WWW-Authenticate`) and `RateLimitExceededError` (`Retry-After`) emit compliant HTTP headers inside `ErrorEnvelope`.

---

### Pattern 2: Complete RBAC Scope Matrix & Ownership Guards (`SEC-02`, `SEC-03`)

**Role-to-Scope Mapping (`api/security.py`):**
- `customer`:
  - `chat:write`, `customers:read`, `conversations:read`, `surveys:write`, `proactive:read`, `stream:read`
- `agent`:
  - All `customer` read scopes (`customers:read`, `conversations:read`, `proactive:read`, `stream:read`) + `chat:write`, `surveys:write`, `handoffs:read`, `handoffs:write`, `proactive:write`, `kb:read`
  - (Note: allowing `agent` `chat:write` and `surveys:write` without `customer_id` binding lets agents act across customers, or restrict `chat:write`/`surveys:write` cleanly—keeping `agent` able to read all customers/conversations/handoffs/proactive/kb aligns with `REQUIREMENTS.md:16`.)
- `admin`:
  - All scopes (`*` or explicit union including `analytics:read`, `settings:write`, `model:retrain`, `kb:write`, `keys:read`, `keys:write`, `demo:reset`).

**Exact Endpoint-to-Scope Matrix (All 17 Existing + 3 New `/api/v1/keys` Endpoints = 20 Routes):**

| Method & Path | Verified Router Source | Allowed Roles | Required Scope | Ownership / Additional Guard |
|---|---|---|---|---|
| `GET /api/v1/health` | `api/routers/health.py:18` | Public (unauthenticated) | None | IP rate-limit only; returns non-PII status/model stats (`HealthResponse`). |
| `POST /api/v1/chat` | `api/routers/chat.py:18` | `customer`, `agent`, `admin` | `chat:write` | If `role == "customer"`: `payload.customer_id == principal.customer_id` (`403` on mismatch). Plus `ChatbotOrchestrator` checks `conv["customer_id"] == payload.customer_id` (`403` IDOR block). |
| `GET /api/v1/customers` | `api/routers/customers.py:23` | `agent`, `admin` | `customers:read` (non-customer) | `customer` role receives `403 FORBIDDEN` (cannot enumerate all customers). |
| `GET /api/v1/customers/{customer_id}` | `api/routers/customers.py:39` | `customer`, `agent`, `admin` | `customers:read` | If `role == "customer"`: `customer_id == principal.customer_id` (`403` on mismatch). |
| `GET /api/v1/conversations/{conversation_id}` | `api/routers/customers.py:55` | `customer`, `agent`, `admin` | `conversations:read` | Load `conv`; if missing -> `404 ENTITY_NOT_FOUND`; if `role == "customer"` and `conv["customer_id"] != principal.customer_id` -> `403 FORBIDDEN`. |
| `GET /api/v1/handoffs` | `api/routers/handoffs.py:25` | `agent`, `admin` | `handoffs:read` | `customer` receives `403 FORBIDDEN`. |
| `POST /api/v1/handoffs/{handoff_id}/claim` | `api/routers/handoffs.py:42` | `agent`, `admin` | `handoffs:write` | `customer` receives `403 FORBIDDEN`. |
| `POST /api/v1/handoffs/{handoff_id}/reply` | `api/routers/handoffs.py:64` | `agent`, `admin` | `handoffs:write` | `customer` receives `403 FORBIDDEN`. |
| `GET /api/v1/proactive/alerts` | `api/routers/proactive.py:23` | `customer`, `agent`, `admin` | `proactive:read` | If `role == "customer"`: if `?customer_id=` is supplied and `!= principal.customer_id` -> `403 FORBIDDEN`; if omitted -> force `customer_id = principal.customer_id`. |
| `POST /api/v1/proactive/scan` | `api/routers/proactive.py:40` | `agent`, `admin` | `proactive:write` | `customer` receives `403 FORBIDDEN`. |
| `POST /api/v1/surveys` | `api/routers/surveys.py:17` | `customer`, `agent`, `admin` | `surveys:write` | Look up `conv = db.get_conversation(payload.conversation_id)` (if missing -> `404 ENTITY_NOT_FOUND`); if `role == "customer"` and `conv["customer_id"] != principal.customer_id` -> `403 FORBIDDEN`. |
| `POST /api/v1/model/retrain` | `api/routers/surveys.py:35` | `admin` | `model:retrain` | Tighter rate limit (`RATE_LIMIT_RETRAIN_REQUESTS`). `customer`/`agent` receive `403 FORBIDDEN`. |
| `GET /api/v1/analytics` | `api/routers/analytics.py:20` | `admin` | `analytics:read` | Contains raw `feedback_records` (`api/routers/analytics.py:31`); `customer`/`agent` receive `403 FORBIDDEN`. |
| `GET /api/v1/kb/docs` | `api/routers/analytics.py:35` | `agent`, `admin` | `kb:read` | Per `SEC-02` (`agent` has `kb/* read`). `customer` receives `403 FORBIDDEN`. |
| `POST /api/v1/settings/threshold` | `api/routers/settings.py:22` | `admin` | `settings:write` | `customer`/`agent` receive `403 FORBIDDEN`. |
| `POST /api/v1/demo/reset` | `api/routers/settings.py:40` | `admin` | `demo:reset` | Also gated by `SETTINGS.enable_demo_endpoints` (`403` when disabled). |
| `GET /api/v1/stream` | `api/routers/stream.py:14` | `customer`, `agent`, `admin` | `stream:read` | `agent`/`admin` receive all events; `customer` receives only events whose payload has `customer_id == principal.customer_id` (handoff/proactive publishers should include `customer_id` in event payload, or suppress events lacking `customer_id` for `customer` subscribers). |
| `POST /api/v1/keys` | New `api/routers/keys.py` | `admin` | `keys:write` | Validates `role in {'customer','agent','admin'}`; requires valid `customer_id` when `role == 'customer'`; returns plaintext key once (`201`). |
| `GET /api/v1/keys` | New `api/routers/keys.py` | `admin` | `keys:read` | Paginated (`PaginatedResponse[APIKeySummarySchema]`); never exposes `key_hash`. |
| `DELETE /api/v1/keys/{key_id}` | New `api/routers/keys.py` | `admin` | `keys:write` | Soft-revokes (`is_active=0`, `revoked_at=utc_now()`); `404` if missing; prevents revoking the caller's own key (`400 DOMAIN_VALIDATION_ERROR`) to avoid accidental admin lockout. |

**Important SSE & EventBus Payload Gap (`api/routers/handoffs.py` & `api/routers/proactive.py`):**
- In `api/routers/handoffs.py:53-60` and `90-97`, `handoff_updated` currently publishes only `{"handoff_id": ..., "conversation_id": ..., "status": ...}` without `customer_id`.
- In `api/routers/proactive.py:50`, `proactive_alert` publishes only `{"count": len(alerts)}` without per-customer IDs.
- Adding `"customer_id": updated["customer_id"]` to `handoff_updated` (and filtering `EventBus.stream(customer_id=principal.customer_id if principal.role == "customer" else None)`) allows `GET /api/v1/stream` to safely filter out other customers' `chat_message`, `handoff_updated`, `proactive_alert`, and admin-only `threshold_updated`/`demo_reset` events from `customer` subscribers!

**Cross-Customer Conversation IDOR Fix in `ChatbotOrchestrator.handle_message` (`SEC-03`):**
- In `services/chatbot_orchestrator.py:47-61`:
  ```python
  conv = self.db.get_conversation(conversation_id) if conversation_id else None
  if conversation_id and conv is None:
      raise ValueError(f"Conversation {conversation_id} not found")
  if conv is not None and conv["customer_id"] != customer_id:
      raise PermissionError(
          f"Conversation {conversation_id} does not belong to customer {customer_id}"
      )
  ```
- In `api/routers/chat.py:25-33`: catch `PermissionError` -> `raise AuthorizationError(str(exc)) from exc` (`403 FORBIDDEN`), and keep `except ValueError as exc: raise EntityNotFoundError(str(exc)) from exc` (`404 ENTITY_NOT_FOUND`). This keeps `services/chatbot_orchestrator.py` decoupled from FastAPI while guaranteeing `403 FORBIDDEN` on cross-customer IDOR even if a caller uses an `agent` or `admin` key with mismatched `customer_id` and `conversation_id`!

---

### Pattern 3: Consistent PII Masking Pipeline (`SEC-04`)

**Verified Gaps Across Services:**
1. `services/chatbot_orchestrator.py:163-170`: passes `user_text=message_text` (raw unredacted input) to `self.scorer.score(...)`. **Fix:** pass `user_text=safe_text`.
2. `services/chatbot_orchestrator.py:216-221`: passes `user_text=message_text` (raw unredacted input) to `self.workflows.execute(...)`. **Fix:** pass `user_text=safe_text`.
3. `services/handoff_service.py:101-124`: `send_agent_reply` passes raw `reply_text` directly to `self.db.add_message(..., text=reply_text, ...)`. **Fix:** call `pii = mask_pii(reply_text)`, store `pii.masked_text`, and include `"pii_redactions": pii.redactions` in message `metadata` if present. Also apply `mask_pii(resolution_notes).masked_text` if `resolution_notes` is non-empty.
4. `services/survey_feedback.py:18-38`: `submit_survey` passes raw `comment` directly to `self.db.save_survey(..., comment=comment)`. **Fix:** call `safe_comment = mask_pii(comment).masked_text` before `self.db.save_survey(...)`. (Also call `mask_pii(first_msg["text"]).masked_text` defensively before `add_feedback_record` — verified idempotent.)

**Verified Preservation of Domain Tokens (`ml/pii_guard.py:8-21`):**
- Executed directly in Python: `mask_pii("my card 4532-8910-2234-4821 pan ABCDE1234F aadhaar 1234-5678-9012 otp 982145 cvv 123 order ORD-1002 amt ₹2,50,000")`:
  - Redacts card -> `XXXX-XXXX-XXXX-4821` (last 4 digits preserved for card workflows)
  - Redacts PAN -> `[PAN-REDACTED]`
  - Redacts Aadhaar -> `[AADHAAR-REDACTED]`
  - Redacts OTP -> `otp [OTP-REDACTED]`
  - Redacts CVV/PIN -> `cvv [SECRET-REDACTED]`
  - **Preserves** `ORD-1002` (and `CLM-8821`, `TXN-8841`, `BILL-309`, `SUB-TL-551`) and `₹2,50,000` (so `ResolutionConfidenceScorer` high-value `>= 50000` detection and Phase 3 `WorkflowEngine` record-ID matching continue to work accurately).
  - Bonus benefit: masking 12-digit Aadhaar and 16-digit card numbers **before** `ResolutionConfidenceScorer.score` prevents `ml/confidence.py:80` (`\d{5,}`) from falsely classifying an Aadhaar or card number as a `>= ₹50,000` high-value financial dispute!

---

### Pattern 4: Per-App Sliding-Window Rate Limiter & Demo Reset Guard (`SEC-05`)

**`InMemoryRateLimiter` (`api/rate_limit.py`):**
```python
class InMemoryRateLimiter:
    def __init__(self, *, enabled: bool = True, window_seconds: int = 60) -> None:
        self.enabled = enabled
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, bucket: str, subject: str, limit: int) -> tuple[bool, int]:
        if not self.enabled or limit <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        key = f"{bucket}:{subject}"
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(math.ceil(q[0] + self.window_seconds - now)))
                return False, retry_after
            q.append(now)
            if not q:
                self._hits.pop(key, None)
            return True, 0
```
- **Subject selection:** `f"key:{principal.key_id}"` when `principal` is present; fallback to `f"ip:{request.client.host if request.client else 'unknown'}"` for unauthenticated routes (`/api/v1/health`) or pre-auth IP throttling.
- **Configuration (`config.py`):**
  - `rate_limit_enabled: bool = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"`
  - `rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))`
  - `rate_limit_default_requests: int = int(os.getenv("RATE_LIMIT_DEFAULT_REQUESTS", "120"))`
  - `rate_limit_chat_requests: int = int(os.getenv("RATE_LIMIT_CHAT_REQUESTS", "30"))`
  - `rate_limit_retrain_requests: int = int(os.getenv("RATE_LIMIT_RETRAIN_REQUESTS", "5"))`
  - `enable_demo_endpoints: bool = os.getenv("ENABLE_DEMO_ENDPOINTS", "true").lower() == "true"` (wait: see **Open Questions** below on default `"true"` vs `"false"`—exposing `enable_demo_endpoints: bool | None = None` on `create_app()` lets tests exercise both enabled and disabled states deterministically!).
- **Error response:** Raise `RateLimitExceededError(retry_after=retry_after)` (`status_code=429`, `code="TOO_MANY_REQUESTS"`, `headers={"Retry-After": str(retry_after)}`), serialized cleanly via `api/errors.py` `ErrorEnvelope`.
- **Testability:** Store `app.state.rate_limiter` inside `create_app(...)` (optionally accepting `rate_limits: dict[str, int] | None = None` or reading `SETTINGS`), so each test `create_app()` has an isolated limiter state and `429` + `Retry-After` can be tested deterministically with a small per-app limit (e.g., `rate_limit_chat=2`).

---

### Pattern 5: Safe `data-*` Event Delegation in `static/app.js` (`SEC-06`)

**Exact Verified Inline Handler Locations:**
- `templates/index.html`: 0 inline `on*=` attributes `[VERIFIED: Select-String]`.
- `static/app.js`:
  1. Line `22-27`: `escapeHtml(str)` only escapes `&`, `<`, `>` (missing `"` and `'`).
  2. Line `182`: `<button type="button" class="btn small accent" onclick="openConversation('${escapeHtml(latest.conversation_id)}')">Open Proactive Chat</button>`
  3. Line `222`: `<button type="button" class="conv-item ${isActive ? "active" : ""}" data-conv-id="${escapeHtml(conv.conversation_id)}" onclick="openConversation('${escapeHtml(conv.conversation_id)}')">`
  4. Line `574`: `<div class="queue-item ${h.handoff_id === state.activeHandoffId ? "active" : ""}" data-handoff-id="${escapeHtml(h.handoff_id)}" tabindex="0" role="button" onclick="selectHandoff('${escapeHtml(h.handoff_id)}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selectHandoff('${escapeHtml(h.handoff_id)}')}">`
  5. Line `706`: `<button type="button" class="btn small primary" onclick="openConversation('${escapeHtml(a.conversation_id)}')">Open Customer Chat</button>`

**Remediation:**
1. Update `escapeHtml` (`static/app.js:22-27`) to escape `&`, `<`, `>`, `"`, and `'`:
   ```javascript
   function escapeHtml(str) {
     return String(str ?? "")
       .replaceAll("&", "&amp;")
       .replaceAll("<", "&lt;")
       .replaceAll(">", "&gt;")
       .replaceAll('"', "&quot;")
       .replaceAll("'", "&#39;");
   }
   ```
2. Replace inline `onclick="..."` on lines `182`, `222`, and `706` with `data-action="open-conversation" data-conv-id="${escapeHtml(id)}"` and bind delegated `click` listeners once at startup on `#proactiveBanner`, `#customerConversationsList`, and `#proactiveAlertsList`.
3. Replace inline `onclick="..."` and `onkeydown="..."` on line `574` with delegated `click` and `keydown` listeners on `#handoffList` reading `item.dataset.handoffId`.
4. Keep `/api/*` paths in `static/app.js` untouched in Phase 2 (`UI-02` migrates `static/app.js` to `/api/v1/*` and API key headers in Phase 5).

### Anti-Patterns to Avoid
- **Auto-generating an unpersisted `API_KEY_PEPPER` on startup:** Invalidates all stored keys in SQLite after every Uvicorn reload or restart.
- **Using `HTTPBearer(auto_error=True)`:** Causes FastAPI to short-circuit with non-uniform `403` before checking `X-API-Key` or passing through `DomainError`.
- **Adding `FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE` on `api_keys`:** Causes `reset_demo_data()` (`db/database.py:222`) to delete customer API keys.
- **Sharing a module-level global rate limiter dict:** Causes `TestClient` suites (which share `client_ip = "testclient"`) to interfere with one another across tests.
- **Forgetting `onkeydown` at `static/app.js:574`:** Leaving `onkeydown="...selectHandoff('${escapeHtml(h.handoff_id)}')"` while removing only `onclick` leaves the exact same attribute-injection XSS vector active.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| OpenAPI security scheme integration | Custom middleware parsing headers and manually patching `app.openapi()` | `fastapi.security.APIKeyHeader(auto_error=False)` + `HTTPBearer(auto_error=False)` via `Security(...)` | Automatically generates OpenAPI 3.1 `securitySchemes` and `/docs` Authorize modal while letting our dependency raise `401 UNAUTHORIZED`. |
| Cryptographic token generation & equality | `random` / `uuid4` tokens or `==` string hash comparisons | `secrets.token_urlsafe(32)` + `hmac.compare_digest` | `uuid4` has 122 bits and predictable version/variant structure; `==` leaks timing side-channels. |
| PII detection regexes | New ad-hoc regexes in `services/*` | Existing `ml.pii_guard.mask_pii()` | Already tested in `tests/test_chatbot.py:211-233` to mask Aadhaar/PAN/Card/OTP/PIN while preserving INR `₹` amounts and order/record IDs. |

**Key insight:** FastAPI's `Security` dependency + Python's `secrets`/`hmac`/`hashlib`/`threading` stdlib solve every Phase 2 requirement cleanly without introducing new third-party dependencies or breaking `ErrorEnvelope`.

## Common Pitfalls

### Pitfall 1: `404 ENTITY_NOT_FOUND` vs `403 FORBIDDEN` Ordering on Ownership Checks
**What goes wrong:** Returning `403` when `conversation_id` does not exist breaks `tests/test_api_v1.py:97` (`GET /api/v1/conversations/CONV-MISSING` expects `404 ENTITY_NOT_FOUND`) for `agent`/`admin`, or leaks existence of IDs across roles.
**Why it happens:** Checking `principal.customer_id` without handling `conv is None`.
**How to avoid:** Fetch entity first: if `conv is None`, raise `EntityNotFoundError` (`404`); if `principal.role == "customer"` and `conv["customer_id"] != principal.customer_id`, raise `AuthorizationError` (`403`). Note that for `GET /api/v1/customers/{customer_id}`, if `principal.role == "customer"` and `customer_id != principal.customer_id`, check `customer_id != principal.customer_id` **before** DB lookup (`403`) so a customer cannot probe which other `customer_id`s exist!

### Pitfall 2: `ChatbotOrchestrator` Silent Conversation Creation on Unknown `conversation_id`
**What goes wrong:** In `services/chatbot_orchestrator.py:47-61`, if a caller sends `conversation_id="CONV-OTHER"` that happens not to exist, `conv` is `None` and line `57` creates a new conversation ignoring the passed ID; if it DOES exist for another customer, it appends to the victim's conversation!
**How to avoid:** When `conversation_id` is provided: if `conv is None`, raise `ValueError(f"Conversation {conversation_id} not found")` (-> `404`); if `conv["customer_id"] != customer_id`, raise `PermissionError(...)` (-> `403`).

### Pitfall 3: Existing 17 Tests Failing Once Auth Is Enforced
**What goes wrong:** `tests/test_chatbot.py` (9 tests) and `tests/test_api_v1.py` (8 tests) currently send unauthenticated `self.client.post("/api/v1/chat", ...)` and `self.client.get("/api/v1/customers", ...)` requests.
**How to avoid:** In `setUp()` of both test classes, mint test API keys via `self.app.state.db.create_api_key(...)` and set `self.client.headers.update({"X-API-Key": self.admin_key})` (while keeping explicit unauthenticated `TestClient(self.app)` and `customer`/`agent`-scoped header tests in dedicated security test methods). Also verify `test_openapi_and_docs_available` checks `components.securitySchemes` (`ApiKeyAuth`, `BearerAuth`).

### Pitfall 4: SSE Stream Holding Open Thread on `401`/`403` vs `200`
**What goes wrong:** Putting rate-limit or auth logic inside the generator returned to `StreamingResponse` returns HTTP `200 text/event-stream` before failing.
**How to avoid:** Resolve `principal = Security(require_scope("stream:read"))` and `RateLimitDep` in the `/api/v1/stream` endpoint signature **before** constructing `StreamingResponse`, so unauthorized or throttled callers immediately receive `401`/`403`/`429` JSON `ErrorEnvelope`.

### Pitfall 5: `test_payload_limit_413_envelope` Execution Order
**What goes wrong:** `PayloadLimitMiddleware` runs at the ASGI layer *before* FastAPI routing/auth (`api/app.py:75`), so `test_payload_limit_413_envelope` (`tests/test_api_v1.py:224-239`) continues to return `413 PAYLOAD_TOO_LARGE` even without auth headers (or with auth headers). Keep `PayloadLimitMiddleware` before routing so oversized unauthenticated payloads are rejected before body parsing or auth DB queries.

## Code Examples

Verified patterns grounded in existing repository code:

### Verbatim Existing Code Requiring Changes
```python
# Source: [VERIFIED: services/chatbot_orchestrator.py:47-61]
        conv = self.db.get_conversation(conversation_id) if conversation_id else None
        ...
        if conv is None:
            conv = self.db.create_conversation(
                customer_id=customer_id,
                industry=customer["industry"],
                detected_language=detected_lang,
            )
```
```python
# Source: [VERIFIED: services/chatbot_orchestrator.py:163-164, 216-221]
        assessment = self.scorer.score(
            user_text=message_text,
            ...
        )
        ...
            workflow_result = self.workflows.execute(
                intent=intent_result["intent"],
                customer=customer,
                language=detected_lang,
                user_text=message_text,
            )
```
```python
# Source: [VERIFIED: services/handoff_service.py:117-124]
        self.db.add_message(
            conversation_id=conv_id,
            sender="human_agent",
            text=reply_text,
            language=lang,
            tone_used="human_specialist",
            metadata={"agent_name": agent_name},
        )
```
```python
# Source: [VERIFIED: services/survey_feedback.py:32-38]
        survey = self.db.save_survey(
            conversation_id=conversation_id,
            customer_id=conv["customer_id"],
            csat_score=csat_clamped,
            resolved_confirmed=resolved_confirmed,
            comment=comment,
        )
```

### FastAPI Security Dependency Skeleton (`api/security.py`)
```python
from dataclasses import dataclass
from fastapi import Depends, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from api.dependencies import get_db
from api.errors import AuthenticationError, AuthorizationError
from config import SETTINGS
from db.database import SupportDatabase

ROLE_SCOPES: dict[str, frozenset[str]] = {
    "customer": frozenset({
        "chat:write", "customers:read", "conversations:read",
        "surveys:write", "proactive:read", "stream:read",
    }),
    "agent": frozenset({
        "chat:write", "customers:read", "conversations:read",
        "surveys:write", "proactive:read", "proactive:write",
        "handoffs:read", "handoffs:write", "kb:read", "stream:read",
    }),
    "admin": frozenset({
        "chat:write", "customers:read", "conversations:read",
        "surveys:write", "proactive:read", "proactive:write",
        "handoffs:read", "handoffs:write", "kb:read", "kb:write",
        "analytics:read", "settings:write", "model:retrain",
        "keys:read", "keys:write", "demo:reset", "stream:read",
    }),
}

api_key_header = APIKeyHeader(name="X-API-Key", scheme_name="ApiKeyAuth", auto_error=False)
bearer_scheme = HTTPBearer(scheme_name="BearerAuth", auto_error=False)

@dataclass(frozen=True)
class Principal:
    key_id: str
    name: str
    role: str
    scopes: frozenset[str]
    customer_id: str | None = None

def get_current_principal(
    x_api_key: str | None = Security(api_key_header),
    bearer: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: SupportDatabase = Depends(get_db),
) -> Principal:
    raw_key = (x_api_key or (bearer.credentials if bearer else "")).strip()
    if not raw_key:
        raise AuthenticationError("Missing API key")
    record = db.authenticate_api_key(raw_key, pepper=SETTINGS.api_key_pepper)
    if not record:
        raise AuthenticationError("Invalid or revoked API key")
    return Principal(
        key_id=record["key_id"],
        name=record["name"],
        role=record["role"],
        scopes=frozenset(record["scopes"]),
        customer_id=record["customer_id"],
    )
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|---|---|---|---|
| Anonymous `/api/v1/*` endpoints (`Phase 1` baseline) | Dual `X-API-Key` + `Authorization: Bearer` hashed in SQLite (`api_keys`) with RBAC scopes & ownership checks | Phase 2 (`SEC-01`..`SEC-03`) | Blocks unauthenticated access, privilege escalation, and cross-customer IDOR. |
| Raw `message_text` passed to scorer/workflows; unmasked agent replies/survey comments | Consistent `mask_pii()` on all inputs before scoring, workflows, and DB writes | Phase 2 (`SEC-04`) | Eliminates PII leakage into `handoffs` / `surveys` / `workflows`. |
| Inline `onclick="..."` / `onkeydown="..."` in `static/app.js` | Escaped quotes in `escapeHtml` + `data-*` delegated listeners | Phase 2 (`SEC-06`) | Eliminates DOM attribute-injection XSS even on malformed IDs. |

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|---|---|---|---|---|
| Python | Runtime & stdlib crypto (`secrets`, `hashlib`, `hmac`) | ✓ | 3.13.5 | — |
| `fastapi` | `APIKeyHeader`, `HTTPBearer`, `Security`, `TestClient` | ✓ | 0.168.2 | — |
| `pydantic` | `/api/v1/keys` request/response schemas | ✓ | 2.13.4 | — |
| `uvicorn` | ASGI server | ✓ | 0.58.0 | — |
| `httpx` | `TestClient` transport | ✓ | 0.28.1 | — |
| `pytest` | Optional test runner | ✗ | — | Use `python -m unittest discover -s tests -p "test_*.py" -v` (17/17 passing). |

## Validation Architecture

### Test Framework
| Property | Value |
|---|---|
| Framework | Python `unittest` (stdlib) + `fastapi.testclient.TestClient` |
| Config file | None (`tests/__init__.py`) |
| Quick run command | `python -m unittest tests.test_security -v` (new Phase 2 module) |
| Full suite command | `python -m unittest discover -s tests -p "test_*.py" -v` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|---|---|---|---|---|
| SEC-01 | `X-API-Key` & `Authorization: Bearer` auth, `401 UNAUTHORIZED` on missing/invalid/revoked keys, `/api/v1/keys` CRUD, OpenAPI `securitySchemes` | integration | `python -m unittest tests.test_security -v` | ❌ Wave 0 (`tests/test_security.py`) |
| SEC-02 | Full 20-route RBAC matrix (`customer` vs `agent` vs `admin` returning `403 FORBIDDEN` on unauthorized scopes) | integration | `python -m unittest tests.test_security -v` | ❌ Wave 0 (`tests/test_security.py`) |
| SEC-03 | Cross-customer IDOR blocked (`403`) in `POST /api/v1/chat`, `GET /api/v1/customers/{id}`, `GET /api/v1/conversations/{id}`, `POST /api/v1/surveys`, `GET /api/v1/proactive/alerts`, and `GET /api/v1/stream` | integration | `python -m unittest tests.test_security -v` | ❌ Wave 0 (`tests/test_security.py`) |
| SEC-04 | `mask_pii()` verified before `ResolutionConfidenceScorer`, `WorkflowEngine`, `HandoffService.send_agent_reply`, and `SurveyFeedbackService.submit_survey` while preserving `ORD-*` and `₹` amounts | unit + integration | `python -m unittest tests.test_security tests.test_chatbot -v` | ❌ Wave 0 (`tests/test_security.py`) |
| SEC-05 | `429 TOO_MANY_REQUESTS` + `Retry-After` on rate-limited endpoints; `POST /api/v1/demo/reset` blocked when `ENABLE_DEMO_ENDPOINTS=false` and for non-admins | integration | `python -m unittest tests.test_security -v` | ❌ Wave 0 (`tests/test_security.py`) |
| SEC-06 | `static/app.js` contains zero inline `onclick=` / `onkeydown=` attributes, `escapeHtml` escapes `"` and `'`, and delegated `data-*` listeners exist | unit (static assertion) | `python -m unittest tests.test_security -v` | ❌ Wave 0 (`tests/test_security.py`) |
| Existing flows | All 17 existing tests in `tests/test_chatbot.py` (9) + `tests/test_api_v1.py` (8) pass with authenticated test headers | regression | `python -m unittest discover -s tests -p "test_*.py" -v` | ✅ Update `setUp()` headers |

### Sampling Rate
- **Per task commit:** `python -m unittest tests.test_security -v`
- **Per wave merge:** `python -m unittest discover -s tests -p "test_*.py" -v`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] Update `tests/test_chatbot.py` and `tests/test_api_v1.py` `setUp()` to mint an `admin` API key via `self.app.state.db.create_api_key(...)` and set `self.client.headers["X-API-Key"]`.
- [ ] Create `tests/test_security.py` covering `SEC-01`..`SEC-06` (`401`, `403`, IDOR, PII masking across all 4 gaps, `429` + `Retry-After`, `ENABLE_DEMO_ENDPOINTS`, and `static/app.js` XSS scan).

## Security Domain

### Applicable ASVS Categories
| ASVS Category | Applies | Standard Control |
|---|---|---|
| V2 Authentication | yes | High-entropy CSPRNG API keys (`secrets.token_urlsafe(32)`), SHA-256 / HMAC-SHA256 hashed at rest in `api_keys`, `hmac.compare_digest`, uniform `401 UNAUTHORIZED` + `WWW-Authenticate` |
| V3 Session Management | no | Stateless per-request API key authentication (`X-API-Key` / `Bearer`); no server sessions or cookies |
| V4 Access Control | yes | Default-deny `require_scope(...)` RBAC (`customer`/`agent`/`admin`), `principal.customer_id` ownership checks, orchestrator `conv["customer_id"] == customer_id` invariant |
| V5 Input Validation & Output Encoding | yes | Pydantic v2 schemas (`api/schemas/keys.py`), `mask_pii()` before scoring/workflows/persistence, `escapeHtml` (`& < > " '`) + `data-*` delegation in `static/app.js` |
| V6 Cryptography | yes | Stdlib `secrets`, `hashlib.sha256`, `hmac.new`, `hmac.compare_digest` — no custom crypto |
| V13 API & Web Service Security | yes | Per-key/per-IP sliding-window rate limiter (`429`), `ENABLE_DEMO_ENDPOINTS` guard, CORS + `PayloadLimitMiddleware` |

### Known Threat Patterns for FastAPI + SQLite + Vanilla JS Stack
| Pattern | STRIDE | Standard Mitigation |
|---|---|---|
| Unauthenticated / anonymous API invocation | Spoofing / EoP | Require `get_current_principal` on every `/api/v1/*` route except `GET /api/v1/health`. |
| Cross-customer conversation / alert / survey IDOR | Information Disclosure / Tampering | Enforce `principal.customer_id` equality on all customer-role requests AND `conv["customer_id"] == customer_id` inside `ChatbotOrchestrator`. |
| Brute-force or DoS against `/chat` and `/model/retrain` | Denial of Service | Sliding-window `InMemoryRateLimiter` keyed by `key_id` / `client_ip` with tight `/chat` and `/model/retrain` budgets. |
| PII leakage into confidence scorer, workflow logs, agent replies, survey comments | Information Disclosure | Mandatory `mask_pii()` before `scorer.score`, `workflows.execute`, `send_agent_reply`, and `submit_survey`. |
| Destructive demo wipe in production | Tampering / DoS | Gate `POST /api/v1/demo/reset` behind both `admin` scope and `SETTINGS.enable_demo_endpoints`. |
| Stored/reflected DOM XSS via inline `onclick`/`onkeydown` | Tampering (XSS) | Escape `"`/`'` in `escapeHtml` and bind `data-*` delegated `addEventListener` handlers. |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|---|---|---|
| A1 | Existing `GET /api/v1/health` stays unauthenticated (`HealthResponse` exposes only model accuracy metrics, threshold, industries, and supported languages — no PII or secrets). | Pattern 2 / RBAC Matrix | If deployment policy requires hiding `model_stats` or `confidence_threshold` from unauthenticated callers, gate details behind optional auth or return minimal `{"status": "ok"}` when unauthenticated. |
| A2 | `ENABLE_DEMO_ENDPOINTS` defaults to `"true"` in local dev (`config.py`) — matching `SERVE_WEB_UI=true` (`config.py:52`) — and should be set `"false"` in `.env.example`/production docs, OR defaults to `"false"` with tests/dev enabling it explicitly. | Pattern 4 / Open Questions | If default is `"false"`, local manual users running `python app.py` without `.env` will get `403` on "Reset Demo" button; if `"true"`, production deployments that forget `.env` rely on `admin` API key scope. |

## Open Questions

1. **Default value of `ENABLE_DEMO_ENDPOINTS` in `config.py`**
   - What we know: `SETTINGS.serve_web_ui` defaults to `"true"` (`config.py:52`), and `REQUIREMENTS.md:39` explicitly notes "(default `true` for local demo, `false` for pure headless deployments)". Meanwhile `tests/test_chatbot.py:252` exercises `POST /api/v1/demo/reset`.
   - What's unclear: Whether `ENABLE_DEMO_ENDPOINTS` should default to `"false"` (secure-by-default) or `"true"` (local demo parity with `SERVE_WEB_UI`).
   - Recommendation: Default `ENABLE_DEMO_ENDPOINTS` to `"false"` in `config.py` for secure-by-default production posture (and expose `enable_demo_endpoints: bool | None = None` on `create_app()` + document `ENABLE_DEMO_ENDPOINTS=true` in `.env.example` and `README.md`), OR default `"true"` if local UI parity is preferred. Either way, `POST /api/v1/demo/reset` always requires `admin` scope.

2. **Minimum `RATE_LIMIT_DEFAULT_REQUESTS` when running the full test suite & UI polling**
   - What we know: `tests/test_chatbot.py` and `tests/test_api_v1.py` make at most ~10 requests per isolated `create_app()` instance.
   - Recommendation: Default `RATE_LIMIT_DEFAULT_REQUESTS=120`, `RATE_LIMIT_CHAT_REQUESTS=30`, `RATE_LIMIT_RETRAIN_REQUESTS=5` per `60`s window, and pass optional `rate_limit_overrides` or `rate_limit_enabled` to `create_app()` so `429` tests run instantaneously without sleeping 60 seconds.

## Sources

### Primary (HIGH confidence)
- In-repo files inspected via `read_file`: `config.py`, `db/database.py`, `services/chatbot_orchestrator.py`, `services/handoff_service.py`, `services/survey_feedback.py`, `services/workflow_engine.py`, `services/proactive_outreach.py`, `services/event_bus.py`, `ml/pii_guard.py`, `ml/confidence.py`, `ml/llm_adapter.py`, `api/app.py`, `api/dependencies.py`, `api/errors.py`, `api/middleware.py`, `api/routers/*.py`, `api/schemas/*.py`, `static/app.js`, `templates/index.html`, `tests/test_chatbot.py`, `tests/test_api_v1.py`, `data/seed_data.py`.
- Installed runtime verification: Python `3.13.5`, `fastapi 0.168.2` (`APIKeyHeader`, `HTTPBearer`, `HTTPAuthorizationCredentials`), `pydantic 2.13.4`, `uvicorn 0.58.0`, `httpx 0.28.1`; full existing suite `17/17` passing via `python -m unittest discover -s tests -p "test_*.py" -v`.

### Secondary (MEDIUM confidence)
- OWASP ASVS v4.0 categories (V2, V3, V4, V5, V6, V13) and STRIDE threat taxonomy applied to FastAPI + SQLite + vanilla JS.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — verified stdlib + installed `fastapi 0.168.2` / `pydantic 2.13.4`.
- Architecture & RBAC matrix: HIGH — mapped every route in `api/routers/*.py` and verified `db/database.py` FK interaction.
- PII gaps & XSS vectors: HIGH — verified exact line numbers and `mask_pii` idempotency in Python.
- Pitfalls & testing: HIGH — verified `unittest` suite runs 17/17 green and `pytest` is absent.

**Research date:** 2026-12-17
**Valid until:** 2027-01-16 (30 days — stable FastAPI/stdlib architecture)
