---
phase: 01-fastapi-foundation
plan: 03
status: complete
subsystem: tests-and-docs
tags: [fastapi, testclient, unittest, openapi, error-envelope, cors, sse, pagination]
dependency-graph:
  requires:
    - 01-01
    - 01-02
  provides:
    - Migrated 9-test behavioral suite on FastAPI TestClient and /api/v1/*
    - Dedicated 8-test API contract suite covering API-01 through API-05
    - FastAPI / Uvicorn Quick Start and /api/v1 documentation in README.md
  affects:
    - tests/test_chatbot.py
    - tests/test_api_v1.py
    - tests/__init__.py
    - api/errors.py
    - README.md
tech-stack:
  added: []
  patterns:
    - FastAPI TestClient with isolated tempfile db_path and model_path
    - StreamingResponse SSE line consumption with early break after connected frame
    - Global 500 exception handler preserving X-Request-ID response header
key-files:
  created:
    - tests/test_api_v1.py
    - tests/__init__.py
  modified:
    - tests/test_chatbot.py
    - api/errors.py
    - README.md
decisions:
  - "Pass isolated tmp_dir / intent_pipeline.joblib to create_app(..., model_path=...) in test setUp so retraining tests never mutate artifacts/models/intent_pipeline.joblib (T-01-08)."
  - "Emit explicit X-Request-ID header in handle_unhandled_exception (api/errors.py) because Starlette ServerErrorMiddleware bypasses RequestContextMiddleware's send_wrapper on unhandled 500 responses."
  - "Add tests/__init__.py so module-qualified unittest invocations (tests.test_chatbot, tests.test_api_v1) resolve the local tests directory instead of site-packages/tests."
requirements:
  - API-01
  - API-02
  - API-03
  - API-04
  - API-05
metrics:
  completed_date: 2026-12-17
---

# Phase 1 Plan 03: Test Migration, API Contract Suite & Docs Summary

**Plan:** `01-03-PLAN.md` (Wave 3)
**Status:** Complete (`Ran 17 tests in 29.336s — OK`)
**One-liner:** Migrated all 9 behavioral tests to FastAPI `TestClient` + `/api/v1/*`, added 8 contract tests in `tests/test_api_v1.py` covering `API-01`..`API-05`, fixed 500 `X-Request-ID` header propagation and `tests` package resolution, and updated `README.md`.

## Delivered Artifacts

- `tests/test_chatbot.py` — Migrated `EnterpriseSupportChatbotTests` from Flask `test_client()` to `fastapi.testclient.TestClient`, passing isolated `model_path=str(self.tmp_dir / "intent_pipeline.joblib")` to `create_app(...)`, switching all routes to `/api/v1/*`, replacing `.get_json()` with `.json()`, updating `handoffs["handoffs"]` to `handoffs["items"]`, and closing `self.client.close()` in `tearDown`. All 9 behavioral tests preserved.
- `tests/test_api_v1.py` — Added `FastAPIV1ContractTests` with 8 contract tests:
  - `test_openapi_and_docs_available` (OpenAPI 3.1, all 17 `/api/v1/*` paths, `ChatResponse`/`ErrorEnvelope`/`PaginatedResponse*` schemas, `/docs` & `/redoc` HTML, `/` excluded from schema)
  - `test_error_envelopes_404_422_400_500` (`NOT_FOUND`, `ENTITY_NOT_FOUND`, `REQUEST_VALIDATION_ERROR`, `DOMAIN_VALIDATION_ERROR`, `INTERNAL_SERVER_ERROR` without traceback leak, matching `X-Request-ID`)
  - `test_request_id_echo_and_generation` (valid header echo, missing and >128-char invalid ID replacement with 32-char hex)
  - `test_cors_preflight_and_expose_headers` (`OPTIONS` preflight + `Access-Control-Expose-Headers: X-Request-ID`)
  - `test_payload_limit_413_envelope` (`>1 MiB` request body returning `413` `PAYLOAD_TOO_LARGE` envelope with `X-Request-ID`)
  - `test_pagination_metadata_across_collections` (`items`, `total`, `limit`, `offset` across `/customers`, `/handoffs`, `/proactive/alerts`, `/kb/docs`)
  - `test_web_ui_toggle_and_sse_stream` (`SERVE_WEB_UI` `True`/`False` toggle and `GET /api/v1/stream` initial `event: connected` + `{"status": "live"}` frame)
  - `test_already_escalated_chat_turn_response_schema` (follow-up turn on an already-escalated conversation serializing `rag_docs=[]`, `workflow_result=None`, empty `breakdown`)
- `README.md` — Updated capabilities #6, #7, and #10 to `/api/v1/settings/threshold`, `/api/v1/stream`, and `/api/v1/model/retrain`, and updated `## Quick Start` for `python app.py` / `uvicorn app:application --host 127.0.0.1 --port 5050` plus `/docs`, `/redoc`, and `/openapi.json`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Missing `X-Request-ID` response header on unhandled 500 responses**
- **Found during:** Task 2 (`test_error_envelopes_404_422_400_500`)
- **Issue:** When an unhandled exception reached `@app.exception_handler(Exception)` in Starlette's outer `ServerErrorMiddleware`, the 500 `JSONResponse` bypassed `RequestContextMiddleware.send_wrapper`, omitting the `X-Request-ID` response header even though `body["error"]["request_id"]` was populated.
- **Fix:** Added `headers={"X-Request-ID": rid}` to `handle_unhandled_exception` in `api/errors.py`.
- **Files modified:** `api/errors.py`

**2. [Rule 3 - Blocking] Local `tests` package shadowed by `site-packages/tests` on module-qualified `unittest` calls**
- **Found during:** Task 1 (`python -m unittest tests.test_chatbot -v`)
- **Issue:** Without `tests/__init__.py`, `python -m unittest tests.test_chatbot -v` resolved `tests` to an unrelated `tests` package in `site-packages`, failing with `ModuleNotFoundError: No module named 'tests.test_chatbot'`.
- **Fix:** Added `tests/__init__.py` so `tests` resolves cleanly to the local repository package.
- **Files created:** `tests/__init__.py`

## Verification Results

- `python -m unittest discover -s tests -v`: `Ran 17 tests in 29.336s` — `OK` (exit code 0)
- `python -m unittest tests.test_chatbot -v`: `Ran 9 tests in 7.556s` — `OK` (exit code 0)
- `python -m unittest tests.test_api_v1 -v`: `Ran 8 tests in 21.516s` — `OK` (exit code 0)

## Self-Check: PASSED

- `tests/test_chatbot.py`: exists and passes all 9 tests
- `tests/test_api_v1.py`: exists and passes all 8 tests
- `tests/__init__.py`: exists
- `api/errors.py`: exists and includes `headers={"X-Request-ID": rid}` on 500 handler
- `README.md`: exists and documents `uvicorn app:application`, `/api/v1/*`, `/docs`, `/redoc`
- `git status`: clean except this newly created `01-03-SUMMARY.md` (note: commits on `main` are intentionally skipped per protected-branch safety assertion)
