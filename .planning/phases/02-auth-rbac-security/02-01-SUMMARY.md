---
phase: 02-auth-rbac-security
plan: 01
status: complete
subsystem: api-security
tags: [fastapi, security, api-keys, sqlite, rbac, pydantic-v2]
requires:
  - 01-fastapi-foundation
provides:
  - api_keys SQLite repository with SHA-256 / HMAC-SHA256 hashing and bootstrap seeding
  - FastAPI Security dependencies (Principal, ROLE_SCOPES, get_current_principal, require_scope, assert_customer_access)
  - DomainError response headers with AuthenticationError (401) and RateLimitExceededError (429)
  - /api/v1/keys admin CRUD tracer slice
affects:
  - 02-02-PLAN
  - 02-03-PLAN
tech-stack:
  added: []
  patterns: [dual-header APIKeyHeader/HTTPBearer auto_error=False, constant-time hmac.compare_digest, soft-revocation api_keys]
key-files:
  created:
    - api/security.py
    - api/schemas/keys.py
    - api/routers/keys.py
  modified:
    - config.py
    - .env.example
    - db/database.py
    - api/errors.py
    - api/schemas/__init__.py
    - api/routers/__init__.py
    - api/app.py
decisions:
  - "Leave API_KEY_PEPPER empty by default rather than auto-generating an ephemeral startup secret that would invalidate persisted keys across restarts."
  - "Omit FOREIGN KEY (customer_id) on api_keys so SupportDatabase.reset_demo_data() preserves customer-scoped API keys."
  - "Resolve empty scopes_json via ROLE_SCOPES[role] in api/security.py to keep db/database.py decoupled from the API security module."
metrics:
  completed_date: 2026-12-17
---

# Phase 2 Plan 01: Core API Key Auth, RBAC Dependencies & `/api/v1/keys` Tracer Slice Summary

**Plan:** `02-01-PLAN.md` (Wave 1)
**Status:** Complete (`DB_KEYS_OK`, `SECURITY_CORE_OK`, `KEYS_TRACER_OK`, `17/17` existing `unittest` cases passing)
**One-liner:** SQLite `api_keys` repository (`SHA-256`/`HMAC-SHA256`, `hmac.compare_digest`, bootstrap seeding), FastAPI dual-header `Security` RBAC dependencies, `401`/`429` error headers, and `/api/v1/keys` admin CRUD wired end-to-end in `create_app()`.

## Delivered Artifacts

### Configuration & Persistence (`config.py`, `.env.example`, `db/database.py`)
- `config.py` — Added `api_key_pepper`, `bootstrap_admin_api_key`, `bootstrap_agent_api_key`, `bootstrap_customer_api_key`, `bootstrap_customer_id` (`"CUST-101"`), `enable_demo_endpoints` (default `False`), and `rate_limit_*` fields (`rate_limit_enabled`, `rate_limit_window_seconds`, `rate_limit_default_requests`, `rate_limit_chat_requests`, `rate_limit_retrain_requests`) to `Settings`.
- `.env.example` — Documented `CORS_ORIGINS`, `MAX_REQUEST_BYTES`, `SERVE_WEB_UI`, `LOG_LEVEL`, `API_KEY_PEPPER`, `BOOTSTRAP_*`, `ENABLE_DEMO_ENDPOINTS=true` (noting `false` default in `config.py`), and `RATE_LIMIT_*`.
- `db/database.py` — Added module-level `hash_api_key(raw_key, pepper="")`, the `api_keys` table and `idx_api_keys_customer` index (without a foreign key on `customer_id`), `_hydrate_api_key`, `create_api_key`, `authenticate_api_key` (with `hmac.compare_digest`, active/revoked checks, and `last_used_at` updates), `list_api_keys`, `get_api_key`, `revoke_api_key` (soft-revoke), and `ensure_bootstrap_keys`.

### Error Headers & Security Dependencies (`api/errors.py`, `api/security.py`)
- `api/errors.py` — Added `429: "TOO_MANY_REQUESTS"` to `_HTTP_STATUS_CODES`, `headers: dict[str, str] | None = None` on `DomainError`, `AuthenticationError` (`401`, `WWW-Authenticate: ApiKey, Bearer`), `RateLimitExceededError` (`429`, `Retry-After`), and forwarded `headers=exc.headers` in `handle_domain_error`.
- `api/security.py` — Implemented `ROLE_SCOPES` (`customer`, `agent`, `admin`), frozen `Principal` dataclass, `APIKeyHeader(auto_error=False)` (`ApiKeyAuth`) + `HTTPBearer(auto_error=False)` (`BearerAuth`), `get_current_principal`, `require_scope(*required_scopes, allowed_roles=None)`, and `assert_customer_access(principal, target_customer_id)`.

### `/api/v1/keys` Tracer Slice & App Factory (`api/schemas/keys.py`, `api/routers/keys.py`, `api/app.py`)
- `api/schemas/keys.py` & `api/schemas/__init__.py` — Added and exported `APIKeyCreateRequest` (with `@model_validator` enforcing `customer_id` iff `role == "customer"`), `APIKeySummarySchema` (omitting `key_hash`), `APIKeyCreateResponse`, and `APIKeyRevokeResponse`.
- `api/routers/keys.py` — Added `POST /api/v1/keys` (`201`, `keys:write`), `GET /api/v1/keys` (`200` paginated, `keys:read`), and `DELETE /api/v1/keys/{key_id}` (`200` soft-revoked, `400` on self-revocation, `404` when missing, `keys:write`).
- `api/routers/__init__.py` — Mounted `keys_router` on `v1_router` and declared `401`, `403`, and `429` `ErrorEnvelope` responses.
- `api/app.py` — Extended `create_app(..., enable_demo_endpoints=..., rate_limit_overrides=...)`, wired `db.ensure_bootstrap_keys(...)` on startup, and stored `app.state.enable_demo_endpoints` and `app.state.rate_limit_overrides`.

## Deviations from Plan

None - plan executed as written. Note: commits were not created directly on `main` per the pre-commit protected-branch safety assertion (`HEAD` is on `main`).

## Known Stubs

None.

## Verification

- Task 1 (`config.py`, `db/database.py`): `DB_KEYS_OK` — confirmed `SETTINGS.enable_demo_endpoints is False`, `rai_cus_` key prefix generation, `reset_demo_data()` preservation of customer API keys, and `authenticate_api_key()` verification (temp dir cleaned up).
- Task 2 (`api/errors.py`, `api/security.py`): `SECURITY_CORE_OK` — confirmed `WWW-Authenticate: ApiKey, Bearer` on `AuthenticationError`, `Retry-After: 5` on `RateLimitExceededError`, and `ROLE_SCOPES` separation between `agent` and `admin`.
- Task 3 (`TestClient` `/api/v1/keys` tracer): `KEYS_TRACER_OK` — confirmed `401` (`UNAUTHORIZED` + `WWW-Authenticate`) without credentials, `201` creating an agent key via `X-API-Key`, `200` listing keys via `Authorization: Bearer` without `key_hash`, `403` for non-admin key, `400` on self-revocation, `200` soft-revocation, `401` on revoked key reuse, and `ApiKeyAuth` + `BearerAuth` in `/openapi.json` `components.securitySchemes` (temp dir cleaned up).
- Regression suite: `python -m unittest discover -s tests -p "test_*.py" -v` — `Ran 17 tests in 31.946s — OK`.

## Self-Check: PASSED
