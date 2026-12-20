---
phase: 06-containerization-ci
plan: 01
status: complete
subsystem: packaging-and-containerization
tags: [deploy-01, deploy-02, requirements, lockfile, docker, dockerfile, dockerignore, docker-compose, postgres, redis]
requires: []
provides:
  - Slim 10-package runtime dependency specification (`requirements.txt`) excluding `torch`, `pandas`, `requests`, and `Flask`
  - Offline training dependency specification (`requirements-train.txt`) extending `requirements.txt` with `torch>=2.5.0` and `pandas>=2.2.0`
  - Deterministic cross-platform pinned lockfiles (`requirements.lock.txt` with 43 runtime packages including `scikit-learn==1.9.0` & `joblib==1.5.3`; `requirements-train.lock.txt` extending it to 54 total packages)
  - Docker build context exclusions (`.dockerignore`) excluding `.git/`, `.planning/`, `.agents/`, `.env*`, `.venv/`, `artifacts/*.db*`, `artifacts/models/neural_intent_head.pt`, `training/`, and `tests/` while preserving `artifacts/models/intent_pipeline.joblib`
  - Multi-stage non-root `Dockerfile` (`python:3.13-slim` `builder` -> `runtime`, `/opt/venv`, `USER resolveai`, `HOST=0.0.0.0 PORT=5050`, `/app/artifacts` & `/app/data` ownership, stdlib `urllib.request` `HEALTHCHECK`)
  - Single-node + scale-profile `docker-compose.yml` (`api` default service with `resolveai_artifacts` volume plus `postgres:17-alpine` and `redis:7-alpine` under `profiles: ["scale"]`)
affects:
  - 06-02
  - 07-postgresql-backend
  - 08-multi-worker-redis
tech-stack:
  added: [docker, docker-compose, postgres:17-alpine, redis:7-alpine]
  patterns: [runtime-vs-training-dependency-split, importlib-metadata-lockfile-closure, multi-stage-python-slim-venv, non-root-resolveai-user, stdlib-urllib-healthcheck, compose-scale-profile]
key-files:
  created:
    - requirements-train.txt
    - requirements.lock.txt
    - requirements-train.lock.txt
    - .dockerignore
    - Dockerfile
    - docker-compose.yml
  modified:
    - requirements.txt
decisions:
  - "Split requirements.txt to 10 direct runtime dependencies (removing torch, pandas, and requests) and moved torch>=2.5.0 and pandas>=2.2.0 to requirements-train.txt extending -r requirements.txt."
  - "Pinned the 43-package runtime closure in requirements.lock.txt (keeping scikit-learn==1.9.0 and joblib==1.5.3 exact for intent_pipeline.joblib compatibility) and 54-package training closure in requirements-train.lock.txt verified via importlib.metadata instead of raw Windows pip freeze."
  - "Configured multi-stage python:3.13-slim Dockerfile (builder -> runtime) installing requirements.lock.txt into /opt/venv, granting resolveai:resolveai ownership on both /app/artifacts and /app/data, binding 0.0.0.0:5050, and probing /api/v1/health via Python stdlib urllib.request."
  - "Defined docker-compose.yml with default api service (resolveai_artifacts:/app/artifacts, SERVE_WEB_UI=${SERVE_WEB_UI:-true}, ENABLE_DEMO_ENDPOINTS=${ENABLE_DEMO_ENDPOINTS:-false}, zero hardcoded rai_* secrets) and postgres:17-alpine + redis:7-alpine under profiles: ['scale']."
actuals:
  tokens: 1275
  tasks: 3
  commits: 2
  plan_head_before: e0d5c400790c5d12b228d688afb4a627836aeb97
  plan_head_after: e873aab15b70973b170272cfebdc96ea5838074a
metrics:
  completed_date: 2026-12-20
---

# Phase 6 Plan 01: Dependency Split, Lockfiles & Containerization Summary

**Plan:** `06-01-PLAN.md` (Wave 1)
**Status:** Complete (`DEPLOY01_LOCK_OK`, `DEPLOY02_DOCKERFILE_OK`, `DEPLOY02_COMPOSE_OK`, `57/57` `unittest` passing, `node --check static/app.js` exit `0`)
**One-liner:** Split slim 10-package runtime dependencies from offline `torch`/`pandas` training dependencies with deterministic `importlib.metadata`-verified lockfiles (`43` runtime / `54` training) and created the multi-stage non-root `Dockerfile`, `.dockerignore`, and `scale`-profile `docker-compose.yml`.

## Delivered Artifacts

### Task 1: Runtime vs Training Dependency Split & Lockfile Closure (`requirements.txt`, `requirements-train.txt`, `requirements.lock.txt`, `requirements-train.lock.txt`)
- Slimmed `requirements.txt` to the 10 direct runtime dependencies (`fastapi>=0.115.6`, `uvicorn[standard]>=0.34.0`, `jinja2>=3.1.0`, `httpx>=0.28.1`, `python-dotenv>=1.0.0`, `scikit-learn>=1.6.0`, `numpy>=2.0.0`, `joblib>=1.4.0`, `pydantic>=2.10.0`, `google-genai>=1.0.0`), removing `torch`, `pandas`, and `requests`. (`4849e90`)
- Created `requirements-train.txt` extending `-r requirements.txt` with `torch>=2.5.0` and `pandas>=2.2.0` for `training/train_models.py`. (`4849e90`)
- Created `requirements.lock.txt` pinning all 43 transitive runtime packages with exact `==` versions verified against `importlib.metadata` (including `scikit-learn==1.9.0` and `joblib==1.5.3` for zero-warning `artifacts/models/intent_pipeline.joblib` loading) and `requirements-train.lock.txt` extending `-r requirements.lock.txt` with the 11 training packages (`54` total). (`4849e90`)

### Task 2: `.dockerignore` and Multi-Stage Non-Root `Dockerfile`
- Created `.dockerignore` excluding `.git/`, `.github/`, `.planning/`, `.agents/`, `.vscode/`, `.venv/`, `venv/`, `__pycache__/`, `*.py[cod]`, `*$py.class`, `.pytest_cache/`, `.env`, `.env.*`, `artifacts/*.db*`, `artifacts/*.jsonl`, `artifacts/models/neural_intent_head.pt`, `training/`, `tests/`, and `README.md` while keeping `artifacts/models/intent_pipeline.joblib` in the build context. (`e873aab`)
- Created multi-stage `Dockerfile` (`python:3.13-slim` `builder` -> `runtime`), installing `requirements.lock.txt` into `/opt/venv`, copying application source, `templates/`, `static/`, `data/`, and `artifacts/models/intent_pipeline.joblib`, setting `HOST=0.0.0.0 PORT=5050 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SUPPORT_DB_PATH=/app/artifacts/support_chatbot.db`, creating system user `resolveai` with `chown -R resolveai:resolveai /app/artifacts /app/data`, switching to `USER resolveai`, exposing `5050`, defining a stdlib `urllib.request` `HEALTHCHECK` against `http://127.0.0.1:5050/api/v1/health`, and setting `CMD ["uvicorn", "app:application", "--host", "0.0.0.0", "--port", "5050"]`. (`e873aab`)

### Task 3: `docker-compose.yml` (`api` + `scale` Profile Postgres & Redis)
- Created `docker-compose.yml` defining the default `api` service (`build` from `.`/`Dockerfile`, port `5050:5050`, `HOST=0.0.0.0`, `SERVE_WEB_UI=${SERVE_WEB_UI:-true}`, `ENABLE_DEMO_ENDPOINTS=${ENABLE_DEMO_ENDPOINTS:-false}`, `SUPPORT_DB_PATH=/app/artifacts/support_chatbot.db`, optional runtime env pass-throughs with zero hardcoded `rai_*` secrets, `resolveai_artifacts:/app/artifacts` named volume, and `/api/v1/health` healthcheck).
- Added `postgres` (`postgres:17-alpine`, `pg_isready` healthcheck, `postgres_data:/var/lib/postgresql/data`) and `redis` (`redis:7-alpine`, `--appendonly yes`, `redis-cli ping` healthcheck, `redis_data:/data`) under `profiles: ["scale"]` with top-level named `volumes`.

## Deviations from Plan

### Environment / Tooling Notes
- Subagent sandbox prevented direct writes to `.git/index.lock`; Tasks 1 (`4849e90`) and 2 (`e873aab`) were committed on `main`, while `docker-compose.yml` (Task 3) remains untracked in the working tree awaiting commit outside the sandbox (alongside planning metadata updates).
- `docker` / `docker compose` CLI is not installed on this Windows host, so syntax and YAML/contract validation ran locally via Python (`yaml.safe_load` + assertions); live `docker compose config -q` and `docker build` execution will run in `.github/workflows/ci.yml` (`06-02-PLAN.md`).

## Verification & Self-Check

- **Task 1 `<verify><automated>`:** Verified `requirements.txt` (10 runtime packages), `requirements-train.txt`, `requirements.lock.txt` (43 exact `==` packages matching `importlib.metadata.version`, `scikit-learn==1.9.0`, `joblib==1.5.3`), `requirements-train.lock.txt` (54 total closure), `joblib.load('artifacts/models/intent_pipeline.joblib')`, and `from api.app import create_app` -> `DEPLOY01_LOCK_OK`.
- **Task 2 `<verify><automated>`:** Verified `.dockerignore` exclusions/preservation and multi-stage `Dockerfile` directives -> `DEPLOY02_DOCKERFILE_OK`.
- **Task 3 `<verify><automated>`:** Verified `docker-compose.yml` `yaml.safe_load` schema, `api` env/volume/healthcheck, `scale` profile `postgres:17-alpine` + `redis:7-alpine`, named volumes, and zero hardcoded `rai_*` secrets -> `DEPLOY02_COMPOSE_OK`.
- **Full Regression & JS Check:** `python -m unittest discover -s tests -v` -> `Ran 57 tests in 65.867s` — `OK` (`0` failures, `0` errors, `0` skips); `node --check static/app.js` -> exit code `0`.

## Self-Check: PASSED
- Verified all 7 target files (`requirements.txt`, `requirements-train.txt`, `requirements.lock.txt`, `requirements-train.lock.txt`, `.dockerignore`, `Dockerfile`, `docker-compose.yml`) exist on disk and pass all automated contract assertions (`5102` total bytes).
- Verified commits `4849e90` and `e873aab` are ancestors of `HEAD` (`e873aab`); `docker-compose.yml` and `.planning/` updates are ready on disk to commit outside the sandbox.
