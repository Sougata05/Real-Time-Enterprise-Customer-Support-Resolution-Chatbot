# Codebase Structure

**Analysis Date:** 2026-12-17

## Directory Layout

```text
Enterprise Customer Support Chatbot/
├── app.py                              # Flask app factory, REST API routes, SSE stream endpoint
├── config.py                           # Centralized environment & runtime settings (`SETTINGS`)
├── requirements.txt                    # Python dependencies (Flask, scikit-learn, torch, google-genai)
├── .env.example                        # Sample environment configuration
├── .gitignore                          # Excludes __pycache__, .env, venv, artifacts/*.db
├── README.md                           # Project overview, mermaid diagram, quickstart commands
├── artifacts/                          # Generated runtime DB, trained models, and SFT export
│   ├── support_chatbot.db              # SQLite database (auto-created/seeded at runtime)
│   ├── sft_finetuning_dataset.jsonl    # Exported LLM supervised fine-tuning dataset
│   └── models/
│       ├── intent_pipeline.joblib      # Serialized scikit-learn TF-IDF + LogisticRegression model
│       └── neural_intent_head.pt       # PyTorch neural intent classifier checkpoint
├── data/                               # Seed data definitions and exported JSON/JSONL copies
│   ├── seed_data.py                    # Canonical tickets, product docs, workflows, customers
│   ├── historical_tickets.jsonl        # Exported historical training tickets
│   ├── product_docs.json               # Exported RAG policy/SLA documents
│   └── resolution_workflows.json       # Exported workflow definitions & risk metadata
├── db/                                 # SQLite persistence layer
│   └── database.py                     # `SupportDatabase` schema, seeding, and CRUD repository
├── ml/                                 # Local NLP, RAG, guardrails, scoring, and LLM adapter
│   ├── confidence.py                   # `ResolutionConfidenceScorer` & `ConfidenceAssessment`
│   ├── intent_model.py                 # `IntentClassifier` & `normalize_noisy_text`
│   ├── language.py                     # `detect_language`, `localize`, `MULTILINGUAL_TO_EN_HINTS`
│   ├── llm_adapter.py                  # `ResponseAdapter` (local NLG + optional Gemini client)
│   ├── pii_guard.py                    # `mask_pii` & `PIIMaskResult`
│   ├── rag_engine.py                   # `KnowledgeRetriever` (TF-IDF RAG over `PRODUCT_DOCS`)
│   └── sentiment.py                    # `analyze_sentiment` & `summarize_sentiment_trajectory`
├── services/                           # Domain orchestration & real-time platform services
│   ├── chatbot_orchestrator.py         # `ChatbotOrchestrator` end-to-end turn coordinator
│   ├── event_bus.py                    # `EventBus` thread-safe SSE pub/sub queue
│   ├── handoff_service.py              # `HandoffService` zero-repeat escalation & agent replies
│   ├── proactive_outreach.py           # `ProactiveOutreachEngine` anomaly scanner
│   ├── survey_feedback.py              # `SurveyFeedbackService` CSAT & closed-loop retraining
│   └── workflow_engine.py              # `WorkflowEngine` stateful INR remediation actions
├── templates/                          # Server-rendered Jinja2 HTML templates
│   └── index.html                      # Single-page 4-tab UI shell
├── static/                             # Frontend JavaScript and CSS
│   ├── app.js                          # Vanilla JS SPA state, API client, DOM renderers, SSE client
│   └── styles.css                      # Light/dark theme CSS variables and responsive layout styles
├── training/                           # Offline model training & dataset export scripts
│   └── train_models.py                 # Trains sklearn + PyTorch models and writes SFT JSONL
├── tests/                              # Automated unit & integration tests
│   └── test_chatbot.py                 # `EnterpriseSupportChatbotTests` (Flask test_client)
└── .planning/                          # GSD planning and codebase analysis documents
    ├── codebase/                       # Architecture, structure, conventions, stack docs
    └── onboarding/                     # Onboarding notes
```

## Directory Purposes

**Root (`/`):**
- Purpose: Hosts application entrypoint (`app.py`), runtime configuration (`config.py`), dependencies (`requirements.txt`), and documentation (`README.md`).
- Key files: `app.py`, `config.py`, `requirements.txt`, `.env.example`

**`services/`:**
- Purpose: Implements core business logic and stateful lifecycle workflows between the Flask API and ML/DB layers.
- Contains: Orchestrator (`chatbot_orchestrator.py`), domain workflow executor (`workflow_engine.py`), live-agent handoff manager (`handoff_service.py`), proactive anomaly detector (`proactive_outreach.py`), CSAT/retraining handler (`survey_feedback.py`), and SSE publisher (`event_bus.py`).

**`ml/`:**
- Purpose: Houses all NLP, guardrail, retrieval, scoring, and response generation components.
- Contains: PII redaction (`pii_guard.py`), language detection/templates (`language.py`), typo-tolerant intent classification (`intent_model.py`), sentiment analysis (`sentiment.py`), TF-IDF RAG (`rag_engine.py`), confidence/escalation scoring (`confidence.py`), and local/Gemini NLG adapter (`llm_adapter.py`).

**`db/`:**
- Purpose: Owns SQLite schema creation, connection management, seeding, and data access.
- Key files: `db/database.py` (defines tables `customers`, `customer_records`, `conversations`, `messages`, `handoffs`, `proactive_alerts`, `surveys`, `feedback_records`).

**`data/`:**
- Purpose: Stores canonical enterprise seed data and exported JSON/JSONL snapshots.
- Key files: `data/seed_data.py` (defines `HISTORICAL_TICKETS`, `PRODUCT_DOCS`, `RESOLUTION_WORKFLOWS`, `SEED_CUSTOMERS`, and `export_training_artifacts()`).

**`training/`:**
- Purpose: Offline training and dataset export pipeline.
- Key files: `training/train_models.py` (builds `intent_pipeline.joblib`, `neural_intent_head.pt`, and `sft_finetuning_dataset.jsonl`).

**`templates/` & `static/`:**
- Purpose: Browser dashboard UI served directly by Flask.
- Key files: `templates/index.html` (4-tab workspace markup), `static/app.js` (REST + `EventSource` client and DOM controllers), `static/styles.css` (design tokens and layout).

**`artifacts/`:**
- Purpose: Stores runtime SQLite database, serialized model weights, and generated SFT dataset.
- Key files: `artifacts/support_chatbot.db`, `artifacts/models/intent_pipeline.joblib`, `artifacts/models/neural_intent_head.pt`, `artifacts/sft_finetuning_dataset.jsonl`.

**`tests/`:**
- Purpose: End-to-end integration and unit test suite using `unittest` and temporary SQLite databases.
- Key files: `tests/test_chatbot.py`.

## Key File Locations

**Entry Points:**
- `app.py`: Web server entrypoint (`python app.py`, exposes `create_app()` factory).
- `training/train_models.py`: Offline training CLI (`python training/train_models.py`).
- `data/seed_data.py`: Standalone seed artifact exporter (`python data/seed_data.py`).
- `tests/test_chatbot.py`: Test runner target (`python -m unittest discover -s tests -v`).

**Configuration:**
- `config.py`: `Settings` dataclass and path constants (`BASE_DIR`, `DATA_DIR`, `ARTIFACTS_DIR`, `MODELS_DIR`, `DB_PATH`).
- `.env.example`: Environment variable reference (`HOST`, `PORT`, `FLASK_DEBUG`, `CONFIDENCE_THRESHOLD`, `CURRENCY_*`, `USE_EXTERNAL_LLM`, `GEMINI_API_KEY`, `FINE_TUNED_MODEL_ID`).

**Core Logic:**
- `services/chatbot_orchestrator.py`: `ChatbotOrchestrator.handle_message()`.
- `services/workflow_engine.py`: `WorkflowEngine.execute()`.
- `services/handoff_service.py`: `HandoffService.escalate_conversation()`, `claim_handoff()`, `send_agent_reply()`.
- `services/proactive_outreach.py`: `ProactiveOutreachEngine.scan_and_notify()`.
- `services/survey_feedback.py`: `SurveyFeedbackService.submit_survey()`, `retrain_from_feedback()`.
- `ml/confidence.py`: `ResolutionConfidenceScorer.score()`.
- `ml/intent_model.py`: `IntentClassifier.predict()`, `train()`.

**Testing:**
- `tests/test_chatbot.py`: Covers grammar normalization, sentiment trajectory, confidence escalation/handoff, PII masking, multilingual detection, proactive outreach, CSAT retraining, and `EventBus`.

## Naming Conventions

**Files:**
- Python modules: `snake_case.py` (`chatbot_orchestrator.py`, `pii_guard.py`, `seed_data.py`).
- Data artifacts: `snake_case.json` / `snake_case.jsonl`.
- Frontend assets: `templates/index.html`, `static/app.js`, `static/styles.css`.

**Directories:**
- Lowercase singular or plural domain names: `db/`, `ml/`, `services/`, `training/`, `data/`, `templates/`, `static/`, `artifacts/`, `tests/`.

## Where to Add New Code

**New Autonomous Support Intent / Workflow:**
- Intent training examples & policy doc: Add entries to `HISTORICAL_TICKETS`, `PRODUCT_DOCS`, and `RESOLUTION_WORKFLOWS` in `data/seed_data.py`.
- Execution logic: Add an `elif intent == ...:` branch in `WorkflowEngine.execute()` (`services/workflow_engine.py`).
- Retrain model: Run `python training/train_models.py` (or `POST /api/model/retrain`).
- Tests: Add integration tests in `tests/test_chatbot.py`.

**New REST Endpoint or SSE Event:**
- Route handler & `event_bus.publish(...)`: Add inside `create_app()` in `app.py`.
- Frontend integration: Add `api(...)` call and `evt.addEventListener(...)` handler in `static/app.js` (and corresponding markup in `templates/index.html`).

**New ML Signal or Guardrail:**
- Module: Place under `ml/` (e.g., `ml/pii_guard.py`, `ml/sentiment.py`, `ml/confidence.py`).
- Integration: Wire into `ChatbotOrchestrator.handle_message()` (`services/chatbot_orchestrator.py`).

**New Proactive Anomaly Rule:**
- Detection rule: Add status check in `ProactiveOutreachEngine.scan_and_notify()` (`services/proactive_outreach.py`) and templates in `LOCALIZED_TEMPLATES` (`ml/language.py`).
- Follow-up context enrichment: Add intent mapping in `services/chatbot_orchestrator.py:76-82`.

**New Supported Language:**
- Language code & detection/templates: Add to `SETTINGS.supported_languages` (`config.py`), `LANGUAGE_NAMES`, `_LANGUAGE_MARKERS`, `LOCALIZED_TEMPLATES`, and `MULTILINGUAL_TO_EN_HINTS` in `ml/language.py`, plus sentiment words in `ml/sentiment.py` and workflow messages in `services/workflow_engine.py`.

## Special Directories

**`artifacts/`:**
- Purpose: Stores runtime SQLite database, trained `.joblib`/`.pt` checkpoints, and exported SFT JSONL.
- Generated: Yes (`config.py` creates directory; `db/database.py` creates `support_chatbot.db`; `training/train_models.py` writes models and SFT JSONL).
- Committed: Partially (`artifacts/*.db` is ignored in `.gitignore`; model binaries and SFT JSONL are present in workspace).

**`data/` JSON/JSONL files (`historical_tickets.jsonl`, `product_docs.json`, `resolution_workflows.json`):**
- Purpose: Serialized exports of `data/seed_data.py` constants.
- Generated: Yes — overwritten on `SupportDatabase.seed_if_empty()` and `reset_demo_data()` via `export_training_artifacts()` (`db/database.py:161, 211`).

**`__pycache__/`:**
- Purpose: Python bytecode cache.
- Generated: Yes.
- Committed: No (ignored in `.gitignore`).

---

*Structure analysis: 2026-12-17*
