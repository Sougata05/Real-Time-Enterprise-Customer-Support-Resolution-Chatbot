---
phase: 05-ui-consumer-tests
plan: 01
status: complete
subsystem: ui-toggle-ssr-and-docs
tags: [fastapi, jinja2, ssr, ui-01, ui-02, css, dark-mode, docs]
requires:
  - 04-async-sse-jobs-webhooks
provides:
  - Explicit `serve_web_ui: bool | None = None` parameter on `create_app()` storing `app.state.serve_web_ui` and gating `create_ui_router()` and `/static` mount
  - Live SQLite-persisted `confidence_threshold` passed from `api/routers/ui.py` (`request.app.state.orchestrator.scorer.threshold`) to `templates/index.html` SSR bindings
  - Topbar `.api-key-group` controls (`#apiKeyInput`, `#saveApiKeyBtn`, `#clearApiKeyBtn`) in `templates/index.html` with zero embedded `rai_*` secrets and zero inline `on*=` attributes
  - Light/dark theme and mobile (`<= 640px`) responsive styles for `.api-key-group` and `.api-key-input` in `static/styles.css`
  - Clarified `SERVE_WEB_UI`, `ENABLE_DEMO_ENDPOINTS`, `X-API-Key` / `BOOTSTRAP_*_API_KEY`, `PATCH /api/v1/settings`, and `202 Accepted` retrain job docs in `.env.example` and `README.md`
affects:
  - 05-02-PLAN
  - 05-03-PLAN
tech-stack:
  added: []
  patterns: [application-factory boolean feature toggle, live orchestrator scorer threshold SSR sync, unauthenticated password-input API key chrome]
key-files:
  created: []
  modified:
    - api/app.py
    - api/routers/ui.py
    - templates/index.html
    - static/styles.css
    - .env.example
    - README.md
decisions:
  - "Exposed `serve_web_ui: bool | None = None` on `create_app()` and stored `app.state.serve_web_ui` so headless mode can be tested and deployed without monkeypatching `SETTINGS`."
  - "Read `request.app.state.orchestrator.scorer.threshold` via `getattr` fallback in `api/routers/ui.py` and formatted with Jinja2 `%.2f` and `|round|int` in `templates/index.html` so SSR matches persisted `system_settings` across restarts."
  - "Added empty `type=\"password\"` `#apiKeyInput`, `#saveApiKeyBtn`, and `#clearApiKeyBtn` in `.topbar-controls` with zero embedded bootstrap keys and zero inline `on*=` attributes ahead of Wave 2 `static/app.js` event binding."
actuals:
  tokens: 2582
  tasks: 2
  commits: 1
  plan_head_before: f74c609f64a0e44c3a6d51de6530afebb38ba6a0
  plan_head_after: fb493783750c3b463d8d36412715395b6321d98f
metrics:
  completed_date: 2026-12-19
---

# Phase 5 Plan 01: SERVE_WEB_UI Toggle, Live Threshold SSR & API Key UI/Docs Summary

**Plan:** `05-01-PLAN.md` (Wave 1)
**Status:** Complete (`UI01_TRACER_OK`, `UI01_CONTROLS_AND_DOCS_OK`, `49/49` `unittest` cases passing)
**One-liner:** Exposed `serve_web_ui` on `create_app()` to cleanly gate `/` and `/static/*` for headless deployments, synced SSR `templates/index.html` thresholds with persisted `orchestrator.scorer.threshold`, added `.api-key-group` controls and responsive light/dark CSS, and updated `.env.example` and `README.md`.

## Delivered Artifacts

### Task 1: End-to-end `SERVE_WEB_UI` Factory Toggle & Live Threshold SSR (`api/app.py`, `api/routers/ui.py`, `templates/index.html`)
- `api/app.py` — Added `serve_web_ui: bool | None = None` to `create_app(...)`, computed `effective_serve_web_ui`, stored `app.state.serve_web_ui`, and gated both `create_ui_router()` and `/static` `StaticFiles` mounting on `effective_serve_web_ui`. (`fb49378`)
- `api/routers/ui.py` — Updated `GET /` (`index`) to read `request.app.state.orchestrator.scorer.threshold` (with safe `getattr` fallback to `SETTINGS.confidence_threshold`) and pass `confidence_threshold` into `TemplateResponse`. (`fb49378`)
- `templates/index.html` — Bound `#thresholdSliderVal`, `#thresholdSlider`, `#confThresholdText`, and `#confThresholdMarker` to `effective_threshold` formatted with `%.2f` and `(effective_threshold * 100)|round|int`. (`fb49378`)

### Task 2: Topbar API Key Controls, Light/Dark CSS & Docs (`templates/index.html`, `static/styles.css`, `.env.example`, `README.md`)
- `templates/index.html` — Added `.api-key-group` inside `.topbar-controls` before `#themeToggleBtn` containing `<label for="apiKeyInput" class="sr-only">`, `#apiKeyInput` (`type="password"`, `placeholder="API Key (rai_...)"`), `#saveApiKeyBtn` ("Connect"), and `#clearApiKeyBtn` ("Clear"), with zero embedded `rai_*` secrets and zero inline `on*=` attributes. (`fb49378`)
- `static/styles.css` — Added `.api-key-group`, `.api-key-input`, and placeholder styling using `--surface-solid`, `--border`, `--text`, and `--muted` across light/dark themes, plus responsive rules inside `@media (max-width: 640px)`. (`fb49378`)
- `.env.example` — Clarified `SERVE_WEB_UI=true` vs `false` pure headless API behavior (`/` and `/static/*` return 404 while `/api/v1/*` and `/docs` stay active). (`fb49378`)
- `README.md` — Updated threshold documentation to `PATCH /api/v1/settings` alongside `POST /api/v1/settings/threshold`, updated `GET /api/v1/stream` (`X-API-Key`) and `POST /api/v1/model/retrain` (`202 Accepted` + `GET /api/v1/jobs/{job_id}`), and added `### Authentication & Configuration` under `## Quick Start` covering `X-API-Key`, `BOOTSTRAP_*_API_KEY`, `SERVE_WEB_UI`, and `ENABLE_DEMO_ENDPOINTS`. (`fb49378`)

## Deviations from Plan

### Environment / Tooling Notes
- Subagent sandbox blocked direct `.git/index.lock` writes during Task 1 `git commit`, and the working tree changes for Tasks 1–2 were committed in `fb49378` (`feat(ui): support headless UI toggle, persisted threshold SSR, and API key controls`).

## Verification & Self-Check

- **Task 1 `<verify><automated>`:** `UI01_TRACER_OK` — `create_app(..., confidence_threshold=0.80, serve_web_ui=True)` returned `200` on `GET /` (with `0.80` and `left: 80%;`) and `GET /static/app.js`; `create_app(..., serve_web_ui=False)` set `app.state.serve_web_ui is False`, returned `404` (`NOT_FOUND` `ErrorEnvelope`) on `GET /` and `GET /static/app.js`, and returned `200` on `GET /api/v1/health` and `GET /docs`.
- **Task 2 `<verify><automated>`:** `UI01_CONTROLS_AND_DOCS_OK` — Verified `#apiKeyInput` (`type="password"`), `#saveApiKeyBtn`, `#clearApiKeyBtn`, zero `rai_(?:adm|agt|cst)_` literals, zero inline `on*=` attributes in `templates/index.html`, `.api-key-group` / `.api-key-input` in `static/styles.css`, and required configuration/auth docs in `.env.example` and `README.md`.
- **Full Test Suite:** `python -m unittest discover -s tests -v` -> `Ran 49 tests in 56.222s` — `OK`.
- **Known Stubs / Follow-up:** `#apiKeyInput`, `#saveApiKeyBtn`, and `#clearApiKeyBtn` are intentionally static DOM controls in Wave 1 and are wired to `localStorage`, `X-API-Key`, and `/api/v1/*` handlers in Wave 2 (`05-02-PLAN.md`).

## Self-Check: PASSED
- Verified all 6 modified files exist on disk (`api/app.py`, `api/routers/ui.py`, `templates/index.html`, `static/styles.css`, `.env.example`, `README.md`) and commit `fb49378` is an ancestor of `HEAD`.
