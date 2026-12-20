# ResolveAI — Real-Time Enterprise Customer Support & Resolution Chatbot

An enterprise-grade, India-ready customer support platform built for **e-commerce (BharatKart Commerce)**, **telecom (BharatTel 5G)**, and **banking & insurance (IndiShield Bank & Insurance)** organizations using **Indian Rupees (`₹` / INR)**. It handles the complete customer service lifecycle from first contact to autonomous resolution, proactive outreach, confidence-gated escalation, zero-repeat live agent handoff, PII masking, multilingual support, sentiment tracking, and closed-loop model improvement.

## System Architecture

```mermaid
flowchart LR
    U[Customer Message] --> P[PII Guardrail<br/>Aadhaar / PAN / Card / OTP]
    P --> L[Auto Language Detection<br/>EN · HI · BN · ES · FR · DE · PT]
    L --> N[Noisy Text & Hinglish/Banglish Normalizer]
    N --> I[Fine-Tuned Intent Classifier + RAG Policy Match]
    U --> S[Real-Time Sentiment & Trajectory Tracker]
    I --> C{Resolution Confidence >= Threshold?}
    S --> C
    C -- Yes --> W[Autonomous INR Workflow Engine]
    W --> R[Empathy-Tuned Multilingual Reply + CSAT Survey]
    R --> F[Feedback Queue & Incremental Retraining]
    C -- No --> H[Zero-Repeat Live Agent Handoff]
    H --> SSE[Real-Time SSE Workbench]
```

## Key Capabilities

1. **Historical Ticket, Product Doc & Workflow Training (`training/train_models.py`, `ml/intent_model.py`, `ml/rag_engine.py`)**
   - Trains a typo-tolerant word + character n-gram intent classifier (`IntentClassifier`) and a PyTorch neural intent head on `data/historical_tickets.jsonl`.
   - Exports a Supervised Fine-Tuning (SFT) JSONL dataset (`artifacts/sft_finetuning_dataset.jsonl`) ready for Gemini / OpenAI / HuggingFace LLM fine-tuning, and supports optional live fine-tuned Gemini inference via `GEMINI_API_KEY` + `FINE_TUNED_MODEL_ID`.
   - Retrieves relevant product SLAs and SOPs via `KnowledgeRetriever` (TF-IDF cosine similarity + metadata boosting).

2. **Poor-Grammar, Hinglish & Banglish Resilience (`ml/intent_model.py`)**
   - Normalizes SMS shorthand, broken grammar, and misspellings (e.g., `"wer my pakage order 1002 not came yet pls hlp"`, `"netwrk down no signl since mornin"`) via `SLANG_TYPO_MAP`, fuzzy domain matching, and `char_wb` n-grams.

3. **PII Masking Guardrails (`ml/pii_guard.py`)**
   - Automatically redacts **Aadhaar**, **PAN**, **16-digit card numbers** (preserving last 4 digits), **OTPs**, and **CVV/MPIN** before storing transcripts or calling external LLMs, while preserving currency amounts such as `₹2,50,000`.

4. **Empathy-Tuned Responses & Real-Time Sentiment Sparkline (`ml/sentiment.py`, `ml/llm_adapter.py`)**
   - Tracks turn-by-turn sentiment score (`-1.0` to `+1.0`), anger score (`0.0` to `1.0`), urgency, and trajectory (`improving`, `stable`, `deteriorating`) rendered as a live SVG sparkline.
   - Dynamically adapts response tone (`empathetic_deescalation`, `reassuring_urgent`, `professional_helpful`, `warm_appreciative`).

5. **Customer Personalization & Autonomous INR Workflows (`services/workflow_engine.py`, `db/database.py`)**
   - Grounds responses in customer tier, lifetime value (`₹`), purchase/account/policy/claim history, and previous interactions, and executes stateful actions in SQLite (`₹500.00` delay credits, instant UPI/bank refunds, encrypted UPI retry links, `₹299.00` outage credits, retroactive `₹499/day` IR Packs, RuPay card freeze/replacement, claim tracking).

6. **Live Confidence Threshold Tuner & Zero-Repeat Handoff (`ml/confidence.py`, `services/handoff_service.py`)**
   - Combines intent certainty, top-2 margin, RAG similarity, context grounding, workflow autonomy/risk, anger, and high-value (`₹50,000+` / Ombudsman / legal) triggers.
   - Live top-bar slider (`PATCH /api/v1/settings` and `POST /api/v1/settings/threshold`) tunes the persisted escalation threshold in real time.
   - Transfers the complete transcript, customer profile, issue classification, confidence breakdown, sentiment summary, and AI-suggested resolution + draft reply to the Live Agent Workbench.

7. **True Real-Time Server-Sent Events (`services/event_bus.py`, `GET /api/v1/stream`)**
   - Pushes live human agent replies, new escalations, proactive alerts, and threshold updates across authenticated `X-API-Key` SSE streams automatically.

8. **Proactive Outreach Engine (`services/proactive_outreach.py`)**
   - Scans operational telemetry for delayed deliveries, failed UPI/card payments, and telecom tower degradations, proactively reaching out in the customer's preferred language (including Hindi and Bengali) and handling short follow-ups like `"retry"`.

9. **Multilingual Support (`ml/language.py`)**
   - Automatic language detection and localized responses across **English (`en`)**, **Hindi (`hi`)**, **Bengali (`bn`)**, **Spanish (`es`)**, **French (`fr`)**, **German (`de`)**, and **Portuguese (`pt`)**.

10. **Post-Interaction CSAT Surveys & Closed-Loop Retraining (`services/survey_feedback.py`)**
    - Collects 1–5 star CSAT ratings and resolution confirmations, queues verified samples into `feedback_records`, and retrains the intent classifier asynchronously via `POST /api/v1/model/retrain` (`202 Accepted`, polled via `GET /api/v1/jobs/{job_id}`).

## Quick Start

### Dependencies (Runtime vs. Offline Training)

ResolveAI separates slim API inference dependencies from offline model training dependencies so production deployments avoid PyTorch/CUDA wheel bloat:

```powershell
# Runtime API only (recommended pinned lockfile; excludes torch/pandas)
pip install -r requirements.lock.txt
# Or unpinned runtime ranges:
pip install -r requirements.txt

# Offline model training (adds torch and pandas for training/train_models.py)
pip install -r requirements-train.lock.txt
# Or unpinned training ranges:
pip install -r requirements-train.txt
```

### Run Locally

```powershell
# 1. Train models & export SFT dataset (requires training dependencies)
python training/train_models.py

# 2. Run test suite
python -m unittest discover -s tests -v

# 3. Start the FastAPI ASGI server (http://127.0.0.1:5050)
python app.py
# Or launch directly via Uvicorn:
uvicorn app:application --host 127.0.0.1 --port 5050
```

Once running, interactive OpenAPI documentation is available at:
- Swagger UI: `http://127.0.0.1:5050/docs`
- ReDoc: `http://127.0.0.1:5050/redoc`
- OpenAPI 3.1 JSON: `http://127.0.0.1:5050/openapi.json`

All versioned REST and SSE endpoints are mounted under `/api/v1/*` (e.g., `POST /api/v1/chat`, `GET /api/v1/customers`, `GET /api/v1/handoffs`, `GET /api/v1/stream`).

### Authentication & Configuration

- **API Key Auth (`X-API-Key` / Bearer):** All `/api/v1/*` endpoints (except `GET /api/v1/health`) require an `X-API-Key` header (or `Authorization: Bearer <key>`). Seed deterministic role keys on startup via `BOOTSTRAP_ADMIN_API_KEY`, `BOOTSTRAP_AGENT_API_KEY`, and `BOOTSTRAP_CUSTOMER_API_KEY` (or let startup print a one-time bootstrap admin key). When using the optional dashboard, paste your key into the topbar **API Key** input and click **Connect**.
- **Headless Mode (`SERVE_WEB_UI`):** Set `SERVE_WEB_UI=true` (default) to serve the optional dashboard at `/` and `/static/*`, or `SERVE_WEB_UI=false` to run a pure headless API (`GET /` and `/static/*` return `404 NOT_FOUND` while `/api/v1/*` and `/docs` remain active).
- **Demo Reset Gate (`ENABLE_DEMO_ENDPOINTS`):** Set `ENABLE_DEMO_ENDPOINTS=true|false` to control whether `POST /api/v1/demo/reset` is enabled (`false` by default in `config.py` for production safety).

## Optional Fine-Tuned Gemini Integration

```powershell
$env:USE_EXTERNAL_LLM = "true"
$env:GEMINI_API_KEY = "your-api-key"
$env:FINE_TUNED_MODEL_ID = "gemini-2.5-flash"
python app.py
```

## Docker & Compose

ResolveAI includes a multi-stage `Dockerfile` (`python:3.13-slim`) running as the non-root `resolveai` user with `/app/artifacts` and `/app/data` writable ownership, `HOST=0.0.0.0`, `PORT=5050`, and a stdlib `urllib.request` `HEALTHCHECK` probing `/api/v1/health`.

### Single-Node SQLite Container

```bash
docker compose up --build
```

- Exposes the API and optional Web UI at `http://127.0.0.1:5050` (override `SERVE_WEB_UI=false` for headless API mode; `ENABLE_DEMO_ENDPOINTS` defaults to `false`).
- Persists `/app/artifacts` (SQLite WAL database + retrained `intent_pipeline.joblib`) via the `resolveai_artifacts` named volume.

### Scale Profile (PostgreSQL + Redis)

```bash
docker compose --profile scale up --build
```

- Starts `api` alongside `postgres:17-alpine` (port `5432`, `postgres_data` volume) and `redis:7-alpine` (port `6379`, `redis_data` volume).

## Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs automatically on every `push` and `pull_request` targeting `main`:

- **`test-and-lint`:** Sets up Python `3.13` (pip cache keyed on `requirements.lock.txt`) and Node.js `20`, installs `pip install -r requirements.lock.txt`, runs `python -m unittest discover -s tests -v`, and checks frontend syntax via `node --check static/app.js`.
- **`docker-validate`:** Runs after `test-and-lint`, validates both default and `--profile scale` configurations with `docker compose config -q`, builds the multi-stage `Dockerfile` via Docker Buildx (`push: false` with GitHub Actions layer cache `type=gha`), and smoke-checks non-root container startup and `/api/v1/health`.
