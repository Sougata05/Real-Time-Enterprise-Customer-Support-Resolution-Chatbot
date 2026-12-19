# Phase 6: Dependency Pinning, Containerization & CI Pipeline — Research

**Researched:** 2026-12-19
**Domain:** Python Packaging & Lockfiles, Multi-Stage Docker / Compose, GitHub Actions CI
**Confidence:** HIGH

## Summary

Phase 6 prepares ResolveAI for reproducible production container builds and automated CI verification without disrupting zero-config local SQLite execution (`python app.py` / `python -m unittest discover -s tests -v`). An AST audit across every Python file in the repository confirms that `torch` is imported **only** in `training/train_models.py` (`training/train_models.py:13-14`), while `pandas`, `requests`, and `Flask` have **zero direct imports** anywhere in the codebase (`requests` is only pulled in transitively by `google-genai==2.10.0`). Splitting runtime dependencies (`requirements.txt`, 13 direct packages -> 43 transitive packages) from training dependencies (`requirements-train.txt`, adding `torch` and `pandas` -> 54 transitive packages) eliminates multi-gigabyte PyTorch/CUDA downloads from the production container image while preserving exact `scikit-learn==1.9.0` and `joblib==1.5.3` compatibility with the serialized `artifacts/models/intent_pipeline.joblib` artifact.

Containerization requires two codebase-specific accommodations uncovered during source inspection: (1) `config.py` defaults `HOST` to `127.0.0.1`, so the container must set `HOST=0.0.0.0` (and pass `--host 0.0.0.0 --port 5050` to `uvicorn app:application`) for port forwarding to work, and (2) `SupportDatabase.__init__()` and `reset_demo_data()` invoke `export_training_artifacts()`, which writes JSON/JSONL files into `/app/data` (`db/database.py:51,366-367,461-463`; `data/seed_data.py:459-470`). Running as a non-root user (`resolveai`) therefore requires writable ownership on **both** `/app/artifacts` (SQLite WAL + `intent_pipeline.joblib` retraining) and `/app/data`.

In this Windows development environment, `Python 3.13.5` and `Node v26.15.0` are installed and all `57/57` unit tests plus `node --check static/app.js` pass, whereas `docker`, `uv`, and `pip-tools` are not installed locally. Accordingly, Phase 6 lockfiles should be pinned with standard `pip`-compatible `==` files (`requirements.lock.txt` and `requirements-train.lock.txt`), local verification must validate YAML/syntax/tests, and full `docker compose config` + `docker build` execution will be gated in `.github/workflows/ci.yml` on `ubuntu-latest`.

**Primary recommendation:** Split `requirements.txt` (runtime-only, no `torch`/`pandas`/`requests`) and `requirements-train.txt` (`-r requirements.txt` + `torch`, `pandas`), generate cross-platform `requirements.lock.txt` and `requirements-train.lock.txt` from the exact transitive closure of `requirements.txt`, build a `python:3.13-slim` multi-stage `Dockerfile` running as non-root `resolveai` with Python-stdlib `HEALTHCHECK` against `/api/v1/health`, and configure `docker-compose.yml` with `api` as default plus `postgres` and `redis` under `profiles: ["scale"]`.

---

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Runtime dependency resolution & lockfiles (`DEPLOY-01`) | Build / Packaging (`requirements*.txt`) | CI Pipeline | Separates slim API inference wheels from offline `torch`/`pandas` training wheels and locks `scikit-learn`/`joblib` ABI |
| ASGI serving, UI toggle & `/api/v1/health` (`DEPLOY-02`) | Container Runtime (`Dockerfile` + `uvicorn`) | Compose Orchestration | `uvicorn app:application` owns HTTP/SSE serving, `SERVE_WEB_UI` SSR/static routing, and Python-based health probing |
| Persistent state & scale backing services (`DEPLOY-02`) | Docker Volumes & Compose Profiles | Application `config.py` | Named volume `/app/artifacts` persists SQLite WAL & retrained models; `profiles: ["scale"]` isolates `postgres`/`redis` for Phases 7–8 |
| Automated test, JS syntax & image build verification (`DEPLOY-03`) | GitHub Actions CI (`.github/workflows/ci.yml`) | Local CLI checks | Runs `unittest`, `node --check static/app.js`, `docker compose config`, and `docker build` on every push/PR |

---

## Phase Requirements

<phase_requirements>
| ID | Description | Research Support |
|----|-------------|------------------|
| DEPLOY-01 | Split runtime vs offline training dependencies (`requirements.txt` slimmed for API inference without `torch`/`pandas` bloat; `requirements-train.txt` for `training/train_models.py`) and generate pinned dependency lockfiles. | Full AST import audit across all `.py` files + `importlib.metadata` closure computation (43 runtime vs 54 training packages), `scikit-learn==1.9.0` / `joblib==1.5.3` pickle version verification, and `google-genai` transitive `requests` analysis. |
| DEPLOY-02 | Add a production-ready multi-stage `Dockerfile`, `.dockerignore`, and `docker-compose.yml` (FastAPI/Uvicorn API service with `/api/v1/health` healthcheck, PostgreSQL, and Redis profiles). | Startup initialization trace (`SupportDatabase`, `IntentClassifier`, `DATA_DIR` writes), non-root `resolveai` permission map (`/app/artifacts` + `/app/data`), `HOST=0.0.0.0:5050` override, stdlib `urllib.request` `HEALTHCHECK`, `.dockerignore` exclusions, and `profiles: ["scale"]` Compose topology. |
| DEPLOY-03 | Add a GitHub Actions CI workflow (`.github/workflows/ci.yml`) running `python -m unittest discover -s tests -v`, `node --check static/app.js`, and Docker build/syntax checks on push and pull requests. | Verified local baseline (`57/57` tests passing, `node --check static/app.js` exit 0), local `docker` absence audit, and `ubuntu-latest` CI workflow with `actions/checkout`, `setup-python` (3.13), `setup-node` (20+), `docker compose config`, and Buildx `docker build`. |
</phase_requirements>

---

## 1. `DEPLOY-01`: Runtime vs Training Dependency Split & Pinned Lockfiles

### Complete Repository Import Audit

Current `requirements.txt` contains (`[VERIFIED: requirements.txt:1-13]`):
```text
fastapi>=0.115.6
uvicorn[standard]>=0.34.0
jinja2>=3.1.0
httpx>=0.28.1
python-dotenv>=1.0.0
scikit-learn>=1.6.0
numpy>=2.0.0
pandas>=2.2.0
joblib>=1.4.0
pydantic>=2.10.0
google-genai>=1.0.0
torch>=2.5.0
requests>=2.32.0
```

An AST import scan across every `.py` file in `app.py`, `config.py`, `api/`, `db/`, `ml/`, `services/`, `data/`, `tests/`, and `training/` confirms the exact usage of every third-party package:

| Package | Imported In | Category | Action in Phase 6 |
|---------|-------------|----------|-------------------|
| `fastapi` | `api/app.py:9`, `api/dependencies.py:7`, `api/errors.py`, `api/rate_limit.py:11`, `api/security.py:8-9`, `api/routers/*.py`, `api/schemas/common.py`, `tests/*.py` | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: api/app.py:9]`) |
| `uvicorn[standard]` | `app.py:10` (`import uvicorn`), ASGI server entrypoint | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: app.py:10]`) |
| `jinja2` | `api/routers/ui.py:7` (`from fastapi.templating import Jinja2Templates`) | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: api/routers/ui.py:7]`) |
| `httpx` | `api/app.py:8`, `services/webhook_service.py:18`, `tests/test_realtime_webhooks.py`, Starlette `TestClient` | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: services/webhook_service.py:18]`) |
| `python-dotenv` | `config.py:10` (`from dotenv import load_dotenv`) | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: config.py:10]`) |
| `scikit-learn` | `ml/intent_model.py:14-18`, `ml/rag_engine.py:8-9`, `training/train_models.py:15` | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: ml/intent_model.py:14-18]`) |
| `numpy` | Required by `scikit-learn` and `scipy` at runtime (no direct `import numpy` in repo `.py` files) | **Runtime (transitive/peer)** | Keep in `requirements.txt` (`[VERIFIED: requirements.txt:7]`) |
| `joblib` | `ml/intent_model.py:13` (`import joblib`) | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: ml/intent_model.py:13]`) |
| `pydantic` | `api/schemas/*.py` (e.g., `api/schemas/health.py:5`: `from pydantic import BaseModel`) | **Runtime** | Keep in `requirements.txt` (`[VERIFIED: api/schemas/health.py:5]`) |
| `google-genai` | `ml/llm_adapter.py:19` (`from google import genai` when `SETTINGS.use_external_llm and SETTINGS.gemini_api_key`) | **Runtime (optional-path)** | Keep in `requirements.txt` (`[VERIFIED: ml/llm_adapter.py:17-21]`) |
| `torch` | `training/train_models.py:13-14` (`import torch`, `import torch.nn as nn`) — **0 runtime/test imports** | **Training-only** | Move to `requirements-train.txt` (`[VERIFIED: training/train_models.py:13-14]`) |
| `pandas` | **0 imports anywhere in repo** (not even `training/train_models.py`) | **Training-only (legacy/offline)** | Move out of `requirements.txt`; include in `requirements-train.txt` per `DEPLOY-01` |
| `requests` | **0 direct imports anywhere in repo**; pulled transitively by `google-genai==2.10.0` (`google-auth[requests]<3.0.0,>=2.48.1`, `requests<3.0.0,>=2.28.1`) | **Transitive only** | Remove from direct `requirements.txt`; retained automatically in `requirements.lock.txt` |
| `Flask` | **0 imports anywhere in repo** (only legacy `FLASK_DEBUG` env fallback in `config.py:39` and `.env.example:4`) | **Unused** | Do not add (`[VERIFIED: config.py:39]`) |

### Artifact Serialization & Transitive Dependency Findings

1. **`intent_pipeline.joblib` Scikit-Learn / Joblib Pinning:**
   Inspecting `artifacts/models/intent_pipeline.joblib` in the active Python `3.13.5` environment shows (`[VERIFIED: active Python 3.13.5 inspect]`):
   - Runtime `scikit-learn`: `1.9.0`, `joblib`: `1.5.3`
   - Pickled pipeline state (`pipeline.__getstate__()['_sklearn_version']`): `'1.9.0'`
   - Model metadata: `{'total_samples': 73, 'base_historical_samples': 71, 'feedback_samples_incorporated': 1, 'num_intents': 11, 'train_accuracy': 1.0, 'cv_accuracy': 0.9039}`
   - **Risk:** `scikit-learn` `joblib` pickles emit `InconsistentVersionWarning` or fail with `AttributeError` across minor versions. Pinning `scikit-learn==1.9.0` and `joblib==1.5.3` in `requirements.lock.txt` guarantees zero-warning loading of the committed `artifacts/models/intent_pipeline.joblib`.
   - Note that `artifacts/models/neural_intent_head.pt` is written by `training/train_models.py:96-100` (`torch.save(...)`) and is **never loaded** by `ml/intent_model.py` or anywhere in `api/`, `services/`, or `tests/`.

2. **`google-genai==2.10.0` Transitive Dependencies:**
   Package metadata from `importlib.metadata` confirms `google-genai 2.10.0` requires:
   `anyio<5.0.0,>=4.8.0`, `google-auth[requests]<3.0.0,>=2.48.1`, `httpx<1.0.0,>=0.28.1`, `pydantic<3.0.0,>=2.12.5`, `requests<3.0.0,>=2.28.1`, `tenacity<9.2.0,>=8.2.3`, `websockets<17.0,>=13.0.0`, `typing-extensions<5.0.0,>=4.14.0`, `distro<2,>=1.7.0`, `sniffio`.
   Note that `torch` and `transformers` are **only** under `extra == "local-tokenizer"`, so default `google-genai` does **not** pull `torch` into runtime!

3. **Windows vs Linux `uvicorn[standard]` Marker Trap (`uvloop`):**
   `uvicorn 0.58.0` declares `uvloop>=0.15.1; (sys_platform != 'win32' and ...) and extra == 'standard'`.
   - Running `pip freeze` on this Windows host omits `uvloop` and emits unrelated global packages (`Flask`, `torch`, `ultralytics`, `jupyterlab`, `pywin32`, etc.).
   - Therefore, lockfiles **must not** be generated via raw `pip freeze`. Instead, compute/curate the exact runtime closure (43 packages) and training closure (54 packages) verified against installed versions:
     - Option A (Recommended): Generate `requirements.lock.txt` (43 pinned packages) and `requirements-train.lock.txt` (54 pinned packages) and install in Docker/CI with `pip install --no-cache-dir -r requirements.lock.txt` (or `pip install --no-cache-dir -r requirements.txt -c requirements.lock.txt`, which enforces exact versions on all 43 packages while allowing `uvicorn[standard]` on Linux to also install `uvloop` if desired). Using `pip install --no-cache-dir -r requirements.lock.txt` guarantees identical deterministic package sets across Windows, macOS, and Linux without requiring a C compiler for `uvloop` (Uvicorn automatically uses `asyncio` event loop when `uvloop` is absent).

4. **`fastapi==0.168.2` + `starlette==1.10.0` + `httpx==0.28.1` Note:**
   Running `unittest` emits `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead.` because `fastapi==0.168.2` / `starlette==1.10.0` still supports `httpx==0.28.1` while recommending `httpx2` for future Starlette versions. All 57 tests pass cleanly on `httpx==0.28.1` (and `services/webhook_service.py` + `tests/test_realtime_webhooks.py` use `httpx` directly), so keep `httpx==0.28.1` pinned in Phase 6.

### Standard Stack

| File | Purpose | Contents / Versions |
|------|---------|---------------------|
| `requirements.txt` | Slim runtime direct dependencies (no `torch`, `pandas`, `requests`) | `fastapi>=0.115.6`, `uvicorn[standard]>=0.34.0`, `jinja2>=3.1.0`, `httpx>=0.28.1`, `python-dotenv>=1.0.0`, `scikit-learn>=1.6.0`, `numpy>=2.0.0`, `joblib>=1.4.0`, `pydantic>=2.10.0`, `google-genai>=1.0.0` |
| `requirements-train.txt` | Offline model training & SFT/PyTorch head dependencies | `-r requirements.txt`, `torch>=2.5.0`, `pandas>=2.2.0` |
| `requirements.lock.txt` | Pinned runtime lockfile (43 packages verified from `importlib.metadata` closure) | Exact `==` pins (`fastapi==0.168.2`, `uvicorn==0.58.0`, `scikit-learn==1.9.0`, `joblib==1.5.3`, `numpy==2.4.6`, `scipy==1.18.0`, `pydantic==2.13.4`, `pydantic_core==2.46.4`, `httpx==0.28.1`, `google-genai==2.10.0`, `Jinja2==3.1.6`, `python-dotenv==1.2.4`, etc.) |
| `requirements-train.lock.txt` | Pinned training lockfile (`-r requirements.lock.txt` + 11 training transitive packages = 54 total) | `-r requirements.lock.txt` plus `torch==2.14.0`, `pandas==3.0.5`, `filelock==4.0.1`, `fsspec==2026.6.0`, `mpmath==1.3.0`, `networkx==3.7`, `python-dateutil==2.9.0.post0`, `setuptools==84.0.0`, `six==1.17.0`, `sympy==1.14.0`, `tzdata==2026.3` |

*Note on Linux `torch` wheel size:* When installing `requirements-train.txt` / `requirements-train.lock.txt` on Linux CPU runners, `torch==2.14.0` declares Linux-only CUDA wheels (`cuda-toolkit`, `nvidia-cudnn-cu13`, `nvidia-nccl-cu13`, `triton`). That only affects `requirements-train*.txt` (not runtime `requirements.txt` / `Dockerfile` / CI `unittest`), and offline CPU training can pass `--index-url https://download.pytorch.org/whl/cpu` if needed.

---

## 2. `DEPLOY-02`: Multi-Stage `Dockerfile`, `.dockerignore`, & `docker-compose.yml`

### Application Startup & Filesystem Behavior Audit

1. **Entrypoint & Host/Port Binding (`app.py`, `config.py`):**
   - `app.py:7` exposes `application = create_app()` (`uvicorn app:application`).
   - `config.py:37-38` defines (`[VERIFIED: config.py:37-38]`):
     ```python
     host: str = os.getenv("HOST", "127.0.0.1")
     port: int = int(os.getenv("PORT", "5050"))
     ```
   - **Pitfall:** Leaving `HOST=127.0.0.1` inside a container makes Uvicorn listen only on container loopback, causing Docker port publishing (`5050:5050`) and host-side probes to fail with connection reset. Set `ENV HOST=0.0.0.0 PORT=5050` in `Dockerfile` and invoke `CMD ["uvicorn", "app:application", "--host", "0.0.0.0", "--port", "5050"]`.

2. **Cold-Start Initialization (`api/app.py:62-81`):**
   - `SupportDatabase()` (`db/database.py:46-51`) opens `DB_PATH` (`os.getenv("SUPPORT_DB_PATH", str(ARTIFACTS_DIR / "support_chatbot.db"))`), sets `PRAGMA journal_mode = WAL`, creates tables/17 indexes, and calls `self.seed_if_empty()`.
   - **Critical Non-Root Permission Requirement:** `seed_if_empty()` (`db/database.py:366-367`) and `reset_demo_data()` (`db/database.py:461-463`) BOTH call `export_training_artifacts()`, which writes three files into `DATA_DIR` (`BASE_DIR / "data"`): `historical_tickets.jsonl`, `product_docs.json`, and `resolution_workflows.json` (`[VERIFIED: data/seed_data.py:459-470]`). If `/app/data` is owned by `root` while the container runs as `USER resolveai`, startup will crash with `PermissionError`! Therefore, the `Dockerfile` **must** `chown -R resolveai:resolveai /app/artifacts /app/data` (or `/app`) before switching to `USER resolveai`.
   - `IntentClassifier()` (`ml/intent_model.py:147-163`) loads `artifacts/models/intent_pipeline.joblib` if present, or trains from `HISTORICAL_TICKETS` on cold start (~350ms) and atomically writes `intent_pipeline.joblib` via `tempfile.NamedTemporaryFile(dir=self.model_path.parent)` + `os.replace()`. Pre-copying `artifacts/models/intent_pipeline.joblib` into `/app/artifacts/models/` AND ensuring `/app/artifacts` is writable by `resolveai` enables both instant startup and live `POST /api/v1/model/retrain` swaps.
   - `db.ensure_bootstrap_keys(...)` (`api/app.py:74-80`) reads `BOOTSTRAP_ADMIN_API_KEY`, `BOOTSTRAP_AGENT_API_KEY`, `BOOTSTRAP_CUSTOMER_API_KEY` from environment variables (or prints a one-time generated admin key to stdout if unset and DB has no keys).

3. **Web UI & Static Assets (`SERVE_WEB_UI`):**
   - `api/app.py:147-153` conditionally mounts `create_ui_router()` (`templates/index.html`) and `StaticFiles(directory=str(BASE_DIR / "static"))` when `SETTINGS.serve_web_ui` is `true` (`SERVE_WEB_UI=true`, default).
   - Both `templates/` and `static/` should be copied into the runtime image regardless of `SERVE_WEB_UI`, so operators can toggle `SERVE_WEB_UI=true|false` at runtime via environment variable without rebuilding the image (`StaticFiles` and `Jinja2Templates` only mount when `effective_serve_web_ui` is `True`).

4. **Container `HEALTHCHECK` Without `curl`:**
   - `GET /api/v1/health` (`api/routers/health.py:19-37`) is unauthenticated and returns HTTP `200` with `{"status": "ok", ...}` (rate-limited by IP via `rate_limit_ip("default")`, default `120` requests per `60s`; a `30s` interval consumes 2 req/min = 1.6% of budget).
   - Because `python:3.13-slim` does not include `curl` or `wget` (`[CITED: docs.docker.com / python:slim]`), use Python stdlib `urllib.request`:
     ```dockerfile
     HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
       CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5050/api/v1/health', timeout=3)"]
     ```
     *Note:* Healthcheck hits `127.0.0.1:5050` inside the container, which works because Uvicorn binds `0.0.0.0:5050`. `urllib.request.urlopen` raises `URLError`/`HTTPError` (non-zero exit) on non-2xx or connection failure.

### Recommended Multi-Stage `Dockerfile` Design

- **Stage 1 (`builder`):** `FROM python:3.13-slim AS builder`
  - Install build-essential only if needed? Wait: check all 43 runtime packages in `requirements.lock.txt` — on `python:3.13-slim` (`linux/amd64` and `linux/arm64`), `scikit-learn==1.9.0`, `numpy==2.4.6`, `scipy==1.18.0`, `pydantic_core==2.46.4`, `cryptography==49.0.0`, `httptools==0.9.0`, `watchfiles==1.3.0`, `websockets==16.0` ship prebuilt `manylinux` wheels on PyPI, so building a virtualenv `/opt/venv` with `python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.lock.txt` requires zero C compiler bloat in most standard `amd64`/`arm64` builds! Using a venv (`/opt/venv`) in `builder` and `COPY --from=builder /opt/venv /opt/venv` into `runtime` gives clean stage isolation (`PATH="/opt/venv/bin:$PATH"`) (`[CITED: docs.docker.com]`).
- **Stage 2 (`runtime`):** `FROM python:3.13-slim AS runtime`
  - `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH" HOST=0.0.0.0 PORT=5050 SUPPORT_DB_PATH=/app/artifacts/support_chatbot.db`
  - `WORKDIR /app`
  - Create non-root system user/group: `RUN groupadd --system resolveai && useradd --system --gid resolveai --create-home resolveai`
  - Copy `/opt/venv` from `builder`
  - Copy application code: `app.py`, `config.py`, `api/`, `db/`, `ml/`, `services/`, `data/`, `templates/`, `static/`, and `artifacts/models/intent_pipeline.joblib` (preserving directory `/app/artifacts/models/`)
  - `RUN mkdir -p /app/artifacts/models /app/data && chown -R resolveai:resolveai /app/artifacts /app/data`
  - `USER resolveai`
  - `EXPOSE 5050`
  - `HEALTHCHECK` using `python -c "import urllib.request; ..."`
  - `CMD ["uvicorn", "app:application", "--host", "0.0.0.0", "--port", "5050"]`

### Recommended `.dockerignore`

Exclude local development, secrets, tests, training-only artifacts, and VCS/planning metadata so build context stays fast and clean:
- `.git/`, `.github/`, `.planning/`, `.agents/`, `.vscode/`
- `.venv/`, `venv/`, `__pycache__/`, `*.py[cod]`, `*$py.class`, `.pytest_cache/`
- `.env`, `.env.*` (except `!.env.example` if desired, though not needed in image)
- `artifacts/*.db`, `artifacts/*.db-wal`, `artifacts/*.db-shm`, `artifacts/models/neural_intent_head.pt`, `artifacts/sft_finetuning_dataset.jsonl`
- `training/`, `tests/`, `README.md`

*Important:* Do **not** ignore `artifacts/models/intent_pipeline.joblib` in `.dockerignore` if you want the pre-trained model baked into `/app/artifacts/models/`; explicitly keep it (e.g., ignore `artifacts/*.db*`, `artifacts/*.jsonl`, `artifacts/models/*.pt`)!

### Recommended `docker-compose.yml` Topology

- **`api` service (default — no `profiles` key):**
  - `build: { context: ., dockerfile: Dockerfile }`
  - `ports: ["5050:5050"]`
  - `environment`: `HOST: "0.0.0.0"`, `PORT: "5050"`, `SERVE_WEB_UI: "${SERVE_WEB_UI:-true}"`, `ENABLE_DEMO_ENDPOINTS: "${ENABLE_DEMO_ENDPOINTS:-false}"`, `SUPPORT_DB_PATH: "/app/artifacts/support_chatbot.db"`, `LOG_LEVEL: "${LOG_LEVEL:-INFO}"`, plus pass-through optional env vars (`API_KEY_PEPPER`, `BOOTSTRAP_ADMIN_API_KEY`, `BOOTSTRAP_AGENT_API_KEY`, `BOOTSTRAP_CUSTOMER_API_KEY`, `USE_EXTERNAL_LLM`, `GEMINI_API_KEY`, `DATABASE_URL`, `REDIS_URL`).
  - `volumes`: `resolveai_artifacts:/app/artifacts` (persists SQLite DB + WAL + retrained `.joblib` models across container restarts).
  - `healthcheck`: matches `Dockerfile` (`python -c "import urllib.request; ..."`).
  - `restart: unless-stopped`
- **`postgres` service (`profiles: ["scale"]`):**
  - `image: postgres:17-alpine`
  - `profiles: ["scale"]`
  - `environment`: `POSTGRES_DB: "${POSTGRES_DB:-resolveai}"`, `POSTGRES_USER: "${POSTGRES_USER:-resolveai}"`, `POSTGRES_PASSWORD: "${POSTGRES_PASSWORD:-resolveai_dev}"`
  - `ports: ["5432:5432"]`
  - `volumes`: `postgres_data:/var/lib/postgresql/data`
  - `healthcheck`: `test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER:-resolveai} -d ${POSTGRES_DB:-resolveai}"]`
- **`redis` service (`profiles: ["scale"]`):**
  - `image: redis:7-alpine`
  - `profiles: ["scale"]`
  - `command: ["redis-server", "--appendonly", "yes"]`
  - `ports: ["6379:6379"]`
  - `volumes`: `redis_data:/data`
  - `healthcheck`: `test: ["CMD", "redis-cli", "ping"]`
- **Top-level `volumes`:** `resolveai_artifacts`, `postgres_data`, `redis_data`.
- **Behavior (`[CITED: docs.docker.com/compose/how-tos/profiles]`):**
  - `docker compose up` starts **only** `api` (zero-config SQLite + in-memory EventBus).
  - `docker compose --profile scale up` starts `api`, `postgres`, and `redis` together (ready for Phases 7 & 8).

---

## 3. `DEPLOY-03`: GitHub Actions CI Workflow (`.github/workflows/ci.yml`)

### Local Environment vs CI Verification Capabilities

Probing this Windows host shows:
- `python --version`: `Python 3.13.5` (available)
- `node --version`: `v26.15.0` (available)
- `docker` / `docker compose`: **NOT installed** (`docker : The term 'docker' is not recognized...`)
- **Impact on Phase 6 Verification:** Offline execution on this workstation can verify `pip` lockfile validity, `python -m unittest discover -s tests -v` (`57/57` passing), `node --check static/app.js` (exit `0`), and YAML parsing of `docker-compose.yml` and `.github/workflows/ci.yml`. Actual `docker compose config` and `docker build` execution will run on GitHub Actions (`ubuntu-latest`), where Docker Engine, Compose v2, and Buildx are preinstalled.

### Recommended `.github/workflows/ci.yml` Structure

Trigger on `push` (e.g., `branches: [main, master]`) and `pull_request`:

1. **Job `test` (`runs-on: ubuntu-latest`):**
   - `actions/checkout@v7` (`[CITED: github.com]`)
   - `actions/setup-python@v7` with `python-version: "3.13"` and `cache: "pip"` + `cache-dependency-path: "requirements.lock.txt"` (`[CITED: github.com]`)
   - `actions/setup-node@v7` with `node-version: "20"` (`[CITED: github.com]`)
   - Install runtime dependencies from pinned lockfile: `python -m pip install --upgrade pip && pip install -r requirements.lock.txt`
   - Run JS syntax check: `node --check static/app.js`
   - Run full test suite: `python -m unittest discover -s tests -v`

2. **Job `docker` (`runs-on: ubuntu-latest`, `needs: test` or parallel):**
   - `actions/checkout@v7`
   - Validate Compose config: `docker compose config -q`
   - `docker/setup-buildx-action@v4` (`[CITED: github.com]`)
   - `docker/build-push-action@v7` with `context: .`, `push: false`, `tags: resolveai:ci`, `cache-from: type=gha`, `cache-to: type=gha,mode=max` (`[CITED: github.com]`) — validates the multi-stage `Dockerfile` build end-to-end on every push/PR without requiring registry credentials!
   - Optional smoke test step inside CI after `docker build` (`load: true`): start container transiently or run `docker run --rm resolveai:ci python -c "from api.app import create_app; app = create_app(); print('OK')"` to prove non-root container startup + `/app/data` + `/app/artifacts` writability! (Wait: if `load: true` is set on `build-push-action`, `docker run --rm` immediately catches any `PermissionError` or missing module in the built image!).

---

## Package Legitimacy Audit

> All Phase 6 packages already exist in the repository's `requirements.txt` and active Python `3.13.5` environment (`[VERIFIED: requirements.txt:1-13]` and `pip show`). No new unverified third-party packages are introduced.

| Package | Registry | Source / Verification | Notes | Verdict | Disposition |
|---------|----------|-----------------------|-------|---------|-------------|
| `fastapi` | PyPI | `requirements.txt:1`, `pip show fastapi` (`0.168.2`) | Core web framework | `[VERIFIED]` | Approved (runtime) |
| `uvicorn` | PyPI | `requirements.txt:2`, `pip show uvicorn` (`0.58.0`) | ASGI server | `[VERIFIED]` | Approved (runtime) |
| `Jinja2` | PyPI | `requirements.txt:3`, `pip show Jinja2` (`3.1.6`) | Optional SSR UI templates | `[VERIFIED]` | Approved (runtime) |
| `httpx` | PyPI | `requirements.txt:4`, `pip show httpx` (`0.28.1`) | Webhook async client + TestClient | `[VERIFIED]` | Approved (runtime) |
| `python-dotenv` | PyPI | `requirements.txt:5`, `pip show python-dotenv` (`1.2.4`) | `.env` loader in `config.py` | `[VERIFIED]` | Approved (runtime) |
| `scikit-learn` | PyPI | `requirements.txt:6`, `pip show scikit-learn` (`1.9.0`) | `IntentClassifier` & TF-IDF RAG | `[VERIFIED]` | Approved (runtime, pinned `1.9.0`) |
| `numpy` | PyPI | `requirements.txt:7`, `pip show numpy` (`2.4.6`) | Array backend for `scikit-learn` | `[VERIFIED]` | Approved (runtime) |
| `joblib` | PyPI | `requirements.txt:9`, `pip show joblib` (`1.5.3`) | Model persistence (`intent_pipeline.joblib`) | `[VERIFIED]` | Approved (runtime, pinned `1.5.3`) |
| `pydantic` | PyPI | `requirements.txt:10`, `pip show pydantic` (`2.13.4`) | Request/response schemas | `[VERIFIED]` | Approved (runtime) |
| `google-genai` | PyPI | `requirements.txt:11`, `pip show google-genai` (`2.10.0`) | Optional Gemini adapter (`ml/llm_adapter.py`) | `[VERIFIED]` | Approved (runtime) |
| `torch` | PyPI | `requirements.txt:12`, `pip show torch` (`2.14.0`) | Used ONLY in `training/train_models.py` | `[VERIFIED]` | Moved to `requirements-train.txt` |
| `pandas` | PyPI | `requirements.txt:8`, `pip show pandas` (`3.0.5`) | Unused in runtime & training code | `[VERIFIED]` | Moved to `requirements-train.txt` |
| `requests` | PyPI | `requirements.txt:13`, `pip show requests` (`2.34.2`) | Unused directly; transitive of `google-genai` | `[VERIFIED]` | Removed from direct `requirements.txt`; kept in lockfile |

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Container health probe | Custom shell script or `apt-get install curl` | Python stdlib `urllib.request.urlopen` | Avoids `apt-get` image bloat & attack surface in `python:3.13-slim` |
| Cross-OS dependency locking | Raw `pip freeze > requirements.lock.txt` on Windows | Transitive closure over `requirements.txt` (`43` packages) | Raw `pip freeze` captures global unrelated packages (`torch`, `Flask`, `jupyterlab`) and Windows-only wheels (`pywin32`) |
| Conditional Postgres/Redis Compose stacks | Separate `docker-compose.scale.yml` file to drift | Compose `profiles: ["scale"]` in single `docker-compose.yml` | Keeps `docker compose up` single-container while `docker compose --profile scale up` enables Phases 7–8 services |
| Docker layer caching in CI | Custom tarball save/restore | `docker/setup-buildx-action@v4` + `docker/build-push-action@v7` (`type=gha`) | Native BuildKit GHA cache with zero boilerplate |

---

## Common Pitfalls

### Pitfall 1: `PermissionError` on `/app/data` Under Non-Root `resolveai` User
**What goes wrong:** Container fails immediately on startup when `SupportDatabase.__init__()` runs `seed_if_empty()` -> `export_training_artifacts()`.
**Why it happens:** `export_training_artifacts()` writes `historical_tickets.jsonl`, `product_docs.json`, and `resolution_workflows.json` to `DATA_DIR` (`BASE_DIR / "data"`) (`[VERIFIED: db/database.py:51,366-367]`, `[VERIFIED: data/seed_data.py:459-470]`), not just `/app/artifacts`.
**How to avoid:** `chown -R resolveai:resolveai /app/artifacts /app/data` before `USER resolveai` in `Dockerfile`.
**Warning signs:** `PermissionError: [Errno 13] Permission denied: '/app/data/historical_tickets.jsonl'` in container logs.

### Pitfall 2: Uvicorn Bound to `127.0.0.1` Inside Container
**What goes wrong:** Container starts and passes internal `HEALTHCHECK`, but `http://localhost:5050` from host fails (`ERR_EMPTY_RESPONSE` / connection reset).
**Why it happens:** `config.py:37` defaults `HOST` to `"127.0.0.1"` (`[VERIFIED: config.py:37]`).
**How to avoid:** Set `ENV HOST=0.0.0.0` in `Dockerfile` and pass `--host 0.0.0.0 --port 5050` in `CMD`.

### Pitfall 3: `scikit-learn` Pickle Version Skew
**What goes wrong:** `joblib.load("artifacts/models/intent_pipeline.joblib")` emits `InconsistentVersionWarning` or raises `AttributeError` in CI/Docker.
**Why it happens:** `intent_pipeline.joblib` was serialized with `scikit-learn==1.9.0` and `joblib==1.5.3` (`[VERIFIED: artifacts/models/intent_pipeline.joblib]`). Unpinned `>=1.6.0` could pull a newer minor version.
**How to avoid:** Pin `scikit-learn==1.9.0` and `joblib==1.5.3` in `requirements.lock.txt`.

### Pitfall 4: Unauthenticated `HEALTHCHECK` Tripping Rate Limit or Failing on Missing `curl`
**What goes wrong:** `curl` missing in `python:3.13-slim` causes `unhealthy` container state, or aggressive healthcheck intervals trigger `429`.
**Why it happens:** `python:3.13-slim` omits `curl`; `/api/v1/health` uses `rate_limit_ip("default")` (`120` req / `60s` by default).
**How to avoid:** Use `python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5050/api/v1/health', timeout=3)"` at `--interval=30s` (2 req/min).

### Pitfall 5: Host Bind-Mount vs Named Volume for `/app/artifacts`
**What goes wrong:** Mounting an empty host directory (`-v ./empty:/app/artifacts`) hides `/app/artifacts/models/intent_pipeline.joblib` baked into the image.
**Why it happens:** Bind mounts shadow container paths, whereas Docker named volumes copy initial image contents on first creation.
**How to avoid:** Use a named volume (`resolveai_artifacts:/app/artifacts`) in `docker-compose.yml`, and rely on `IntentClassifier.load_or_train()`'s built-in cold-start fallback if an empty bind mount is ever attached.

---

## Code Examples

### Verified Runtime Closure (`requirements.lock.txt` — 43 Packages)

Verified via `importlib.metadata` against the active Python `3.13.5` environment:

```text
annotated-doc==0.0.7
annotated-types==0.7.0
anyio==4.14.1
certifi==2026.6.17
cffi==2.0.0
charset-normalizer==3.4.7
click==8.5.0
cryptography==49.0.0
distro==1.9.0
fastapi==0.168.2
google-auth==2.55.1
google-genai==2.10.0
h11==0.16.0
httpcore==1.0.9
httptools==0.9.0
httpx==0.28.1
idna==3.18
Jinja2==3.1.6
joblib==1.5.3
MarkupSafe==3.0.2
narwhals==2.24.0
numpy==2.4.6
opentelemetry-api==1.46.2
pyasn1==0.6.3
pyasn1_modules==0.4.2
pycparser==3.0
pydantic==2.13.4
pydantic_core==2.46.4
python-dotenv==1.2.4
PyYAML==6.0.3
requests==2.34.2
scikit-learn==1.9.0
scipy==1.18.0
sniffio==1.3.1
starlette==1.10.0
tenacity==9.1.4
threadpoolctl==3.6.0
typing-inspection==0.4.2
typing_extensions==4.15.0
urllib3==2.7.0
uvicorn==0.58.0
watchfiles==1.3.0
websockets==16.0
```

---

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Runtime, tests, lockfile verification | ✓ | 3.13.5 | — |
| `pip` | Dependency installation | ✓ | 25.1.1 | — |
| Node.js | `node --check static/app.js` + `test_ui_consumer.py` | ✓ | v26.15.0 | — |
| Docker CLI / Compose | Local `docker build` / `docker compose config` | ✗ | — | Validate YAML/Dockerfile syntax locally; execute `docker compose config` + `docker build` in GitHub Actions CI |
| `uv` / `pip-tools` | Automated lockfile compilation | ✗ | — | Generate `requirements*.lock.txt` via Python `importlib.metadata` closure verified against `pip` |

**Missing dependencies with no fallback:** None blocking planning/implementation (Docker builds run in CI; all application tests run locally).

**Missing dependencies with fallback:**
- Docker Engine/Compose absent locally -> validate Compose & CI YAML syntax via `PyYAML` locally and verify full Docker build in `.github/workflows/ci.yml`.
- `uv` / `pip-tools` absent locally -> emit standard `pip`-installable `requirements.lock.txt` / `requirements-train.lock.txt` directly from verified transitive closures.

---

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | Python stdlib `unittest` + Node CLI (`node --check`) |
| Config file | none (stdlib discovery: `tests/`) |
| Quick run command | `python -m unittest tests.test_api_v1 tests.test_ui_consumer -v` |
| Full suite command | `python -m unittest discover -s tests -v; node --check static/app.js` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DEPLOY-01 | `requirements.txt` excludes `torch`/`pandas`/`requests`, `requirements-train.txt` includes them, lockfiles pin exact versions & runtime imports succeed without `torch`/`pandas` | unit / smoke | `python -m unittest tests.test_packaging_ci -v` | ❌ Wave 0 |
| DEPLOY-02 | `Dockerfile` (multi-stage, non-root `resolveai`, `HEALTHCHECK`, `0.0.0.0:5050`), `.dockerignore`, `docker-compose.yml` valid YAML with `api` + `scale` profile (`postgres`, `redis`) | unit / config | `python -m unittest tests.test_packaging_ci -v` (plus `docker compose config -q` & `docker build` in CI) | ❌ Wave 0 |
| DEPLOY-03 | `.github/workflows/ci.yml` valid YAML triggering on push/PR, running `unittest`, `node --check static/app.js`, and Docker build | unit / CI | `python -m unittest tests.test_packaging_ci -v` + full `unittest` + `node --check static/app.js` | ❌ Wave 0 |

### Sampling Rate
- **Per task commit:** `python -m unittest discover -s tests -v`
- **Per wave merge:** `python -m unittest discover -s tests -v` and `node --check static/app.js`
- **Phase gate:** Full `unittest` suite green (`57+` tests) + `node --check static/app.js` exit `0` + CI workflow YAML & Compose YAML validated before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_packaging_ci.py` — automated contract checks for `DEPLOY-01` (runtime vs training dep split, no `torch`/`pandas` in `requirements.txt`, lockfile pins match), `DEPLOY-02` (`Dockerfile` directives, `.dockerignore` coverage, `docker-compose.yml` schema + `scale` profile services), and `DEPLOY-03` (`.github/workflows/ci.yml` triggers and required test/JS/Docker steps).

---

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V1 Architecture & Build | yes | Multi-stage `Dockerfile` (`builder` -> `runtime`), `.dockerignore` excluding `.env`, `.git`, local `.db`, and training weights |
| V4 Access Control (Container) | yes | Non-root `resolveai` user inside container (`USER resolveai`), least-privilege writable ownership limited to `/app/artifacts` and `/app/data` |
| V5 Input / Secret Hygiene | yes | No hardcoded `API_KEY_PEPPER`, `GEMINI_API_KEY`, or bootstrap API keys in `Dockerfile`, `docker-compose.yml`, or `ci.yml`; pass via env vars at runtime |
| V14 Configuration | yes | `ENABLE_DEMO_ENDPOINTS` defaults to `false` in Compose/container (`${ENABLE_DEMO_ENDPOINTS:-false}`); pinned lockfile dependencies reduce supply-chain drift |

### Known Threat Patterns for Container & CI Stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Secret leakage into Docker image layers | Information Disclosure | Exclude `.env` and `*.db` in `.dockerignore`; inject secrets only via container runtime env |
| Container escape / root privilege abuse | Elevation of Privilege | Run `uvicorn` as unprivileged `resolveai` user; drop build tools from final `runtime` stage |
| Dependency supply-chain drift | Tampering | Pin all transitive packages in `requirements.lock.txt` and `requirements-train.lock.txt` |

---

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `postgres:17-alpine` and `redis:7-alpine` are appropriate Compose images for Phases 7–8 | Section 2 (`docker-compose.yml`) | Minimal; standard official images, tag can be updated if Phases 7–8 require a specific minor version |
| A2 | Prebuilt Linux `manylinux` wheels exist on PyPI for all 43 runtime packages on Python 3.13 (`amd64`/`arm64`) | Section 2 (`Dockerfile`) | Low; if a wheel is missing on a niche architecture, `builder` stage can add `gcc` without polluting `runtime` |

---

## Sources

### Primary (HIGH confidence)
- In-repo source audit (`requirements.txt`, `app.py`, `config.py`, `api/app.py`, `api/routers/ui.py`, `api/routers/health.py`, `db/database.py`, `data/seed_data.py`, `ml/intent_model.py`, `ml/llm_adapter.py`, `training/train_models.py`, `tests/*.py`)
- Active Python `3.13.5` environment (`importlib.metadata`, `pip show`, `joblib.load('artifacts/models/intent_pipeline.joblib')`)
- Baseline verification run: `python -m unittest discover -s tests -v` (`57/57` OK), `node --check static/app.js` (exit `0`)

### Secondary (MEDIUM confidence)
- [Docker Docs — Compose Profiles & Multi-stage Python slim healthchecks](https://docs.docker.com) — `profiles: ["scale"]`, `/opt/venv` builder copy, Python stdlib `urllib.request` healthcheck
- [GitHub Actions Documentation](https://github.com) — `actions/checkout@v7`, `actions/setup-python@v7`, `actions/setup-node@v7`, `docker/setup-buildx-action@v4`, `docker/build-push-action@v7`

## Metadata

**Confidence breakdown:**
- Standard stack & dependency split: HIGH — verified via full AST import scan and `importlib.metadata` closure on active Python 3.13.5
- Container & Compose architecture: HIGH — verified against `config.py`, `db/database.py`, `ml/intent_model.py`, and `api/app.py`
- CI pipeline: HIGH — test & JS commands verified locally; GitHub Actions syntax cited from docs (Docker build unrun locally because `docker` CLI is absent on this Windows host)

**Research date:** 2026-12-19
**Valid until:** 2027-01-18 (30 days)
