# Technology Stack

**Analysis Date:** 2026-12-17

## Languages

**Primary:**
- Python 3.13.5 - Backend web server (`app.py`), configuration (`config.py`), database layer (`db/database.py`), ML/NLP pipeline (`ml/`), business services (`services/`), training pipeline (`training/train_models.py`), seed data (`data/seed_data.py`), and tests (`tests/test_chatbot.py`)

**Secondary:**
- JavaScript (ES6+, Vanilla) - Single-page dashboard client, REST API calls (`fetch`), and SSE listener (`static/app.js`)
- HTML5 / Jinja2 - Server-rendered dashboard shell (`templates/index.html`)
- CSS3 - Custom design tokens, light/dark themes, and responsive layout (`static/styles.css`)
- SQL (SQLite dialect) - Relational schema and queries (`db/database.py`)
- JSON / JSONL - Knowledge base, workflow definitions, historical tickets, and SFT export (`data/*.json`, `data/historical_tickets.jsonl`, `artifacts/sft_finetuning_dataset.jsonl`)

## Runtime

**Environment:**
- Python 3.13.5 (CPython)
- Built-in WSGI development server via Flask (`app.py`)

**Package Manager:**
- `pip` with `requirements.txt`
- Lockfile: Missing (only `requirements.txt` with `>=` minimum version constraints is present)

## Frameworks

**Core:**
- Flask `>=3.1.0` (installed `3.1.1`) - HTTP routing, Jinja2 template rendering, JSON APIs, and `stream_with_context` SSE streaming (`app.py`)

**ML / NLP / Neural:**
- scikit-learn `>=1.6.0` (installed `1.9.0`) - `TfidfVectorizer` (word 1-2 n-grams & `char_wb` 3-5 n-grams), `FeatureUnion`, `Pipeline`, `LogisticRegression`, `StratifiedKFold`, `cross_val_score`, `accuracy_score`, and `cosine_similarity` (`ml/intent_model.py`, `ml/rag_engine.py`, `training/train_models.py`)
- PyTorch `>=2.5.0` (installed `2.14.0`) - `torch.nn.Sequential` MLP intent head (`Linear -> ReLU -> Dropout(0.15) -> Linear`), `AdamW`, `CrossEntropyLoss` trained over `char_wb` TF-IDF vectors (`training/train_models.py`, saved to `artifacts/models/neural_intent_head.pt`)
- joblib `>=1.4.0` (installed `1.5.3`) - Serialization and loading of the scikit-learn intent pipeline and training stats (`artifacts/models/intent_pipeline.joblib` via `ml/intent_model.py`)
- Custom Python ML/NLP modules - Rule- and lexicon-based PII redaction (`ml/pii_guard.py`), keyword/script language detection & localization across 7 languages (`ml/language.py`), lexicon/structural sentiment & anger scoring (`ml/sentiment.py`), multi-signal confidence scoring (`ml/confidence.py`), and response tone/LLM adapter (`ml/llm_adapter.py`)

**Database:**
- SQLite 3 (Python standard library `sqlite3`) - File-backed relational store with foreign keys enabled (`PRAGMA foreign_keys = ON`) and `check_same_thread=False` (`db/database.py`, persisted at `artifacts/support_chatbot.db`)

**Frontend:**
- Vanilla JavaScript + HTML5 + CSS3 (no frontend framework, bundler, or `package.json`) - 4-tab dashboard (`Customer Chat`, `Live Agent Workbench`, `Proactive Outreach`, `Analytics & ML Lab`), `EventSource` SSE client, SVG sentiment sparkline rendering, and `localStorage` theme persistence (`templates/index.html`, `static/app.js`, `static/styles.css`)

**Testing:**
- Python `unittest` (standard library) + Flask `app.test_client()` + `tempfile.mkdtemp` (`tests/test_chatbot.py`)

**Build/Dev:**
- Python standard library scripts (`training/train_models.py`, `data/seed_data.py`); no build tool or task runner configured

## Key Dependencies

**Critical:**
- `Flask>=3.1.0` (`3.1.1`) - Web application framework and REST/SSE API host (`app.py`)
- `scikit-learn>=1.6.0` (`1.9.0`) - Intent classification pipeline (`ml/intent_model.py`) and TF-IDF RAG retrieval (`ml/rag_engine.py`)
- `joblib>=1.4.0` (`1.5.3`) - Persistence for `artifacts/models/intent_pipeline.joblib` (`ml/intent_model.py`)
- `torch>=2.5.0` (`2.14.0`) - Training and checkpointing the neural intent head (`training/train_models.py`)
- `google-genai>=1.0.0` (`2.10.0`) - Optional external Gemini LLM inference client (`ml/llm_adapter.py`)

**Declared in `requirements.txt` (not directly imported in source files inspected):**
- `numpy>=2.0.0` (`2.4.6`) - Transitive/scientific array runtime for `scikit-learn` and `torch`
- `pandas>=2.2.0` (`3.0.5`) - Listed in `requirements.txt`
- `pydantic>=2.10.0` (`2.13.4`) - Listed in `requirements.txt` (transitive dependency of `google-genai`; app config uses stdlib `dataclasses`)
- `requests>=2.32.0` (`2.34.2`) - Listed in `requirements.txt`

## Configuration

**Environment:**
- Configured via `os.getenv` in `config.py` with `.env.example` as template (`.env` file is not present in workspace; `.gitignore` ignores `.env` and `artifacts/*.db`). Note: `python-dotenv` is not used, so environment variables must be exported in the shell/runtime.
- Key runtime settings in `config.py`: `HOST` (`127.0.0.1`), `PORT` (`5050`), `FLASK_DEBUG` (`false`), `SUPPORT_DB_PATH` (`artifacts/support_chatbot.db`), `CONFIDENCE_THRESHOLD` (`0.65`), `CURRENCY_SYMBOL` (`₹`), `CURRENCY_CODE` (`INR`), `USE_EXTERNAL_LLM` (`false`), `GEMINI_API_KEY`, `FINE_TUNED_MODEL_ID` (`gemini-2.5-flash`).
- Hardcoded enterprise profiles in `config.py`: `industries` (`ecommerce`: BharatKart Commerce, `telecom`: BharatTel 5G, `banking`: IndiShield Bank & Insurance) and `supported_languages` (`en`, `es`, `fr`, `de`, `hi`, `bn`, `pt`).

**Build / Training Artifacts:**
- `training/train_models.py` trains `artifacts/models/intent_pipeline.joblib` (560,018 bytes) and `artifacts/models/neural_intent_head.pt` (533,387 bytes), and exports `artifacts/sft_finetuning_dataset.jsonl` (47,883 bytes).
- `data/seed_data.py` exports `data/historical_tickets.jsonl`, `data/product_docs.json`, and `data/resolution_workflows.json`.

## Platform Requirements

**Development:**
- Python 3.13+ (or compatible Python 3 with `requirements.txt` packages)
- Run `python training/train_models.py` to generate model artifacts and SFT JSONL, `python -m unittest discover -s tests -v` for tests, and `python app.py` to serve on `http://127.0.0.1:5050`

**Production:**
- Not configured for a specific cloud/container target (no `Dockerfile`, `Procfile`, or WSGI server like Gunicorn/Waitress in `requirements.txt`).
- Note: `services/event_bus.py` uses an in-memory `threading.Lock` and `queue.Queue` per SSE subscriber, and `db/database.py` uses local SQLite (`artifacts/support_chatbot.db`), which assumes a single-process deployment.

---

*Stack analysis: 2026-12-17*
