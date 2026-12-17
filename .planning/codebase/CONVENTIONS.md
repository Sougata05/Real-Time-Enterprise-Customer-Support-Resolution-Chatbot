# Coding Conventions

**Analysis Date:** 2026-12-17

## Naming Patterns

**Files and Directories:**
- Use `snake_case.py` for all Python modules across `ml/`, `services/`, `db/`, `training/`, `data/`, and `tests/` (e.g., `services/chatbot_orchestrator.py`, `ml/pii_guard.py`, `training/train_models.py`).
- Prefix test modules with `test_` inside `tests/` (`tests/test_chatbot.py`).

**Classes:**
- Use `PascalCase` for all classes, services, and dataclasses (`Settings` in `config.py`, `SupportDatabase` in `db/database.py`, `ChatbotOrchestrator` in `services/chatbot_orchestrator.py`, `ConfidenceAssessment` in `ml/confidence.py`, `PIIMaskResult` in `ml/pii_guard.py`, `SentimentResult` in `ml/sentiment.py`).

**Functions, Methods, and Variables:**
- Use `snake_case` for all functions, methods, parameters, and local variables (`handle_message`, `detect_language`, `mask_pii`, `analyze_sentiment`).
- Prefix internal helper functions and private methods/attributes with a single leading underscore (`_build_pipeline` in `ml/intent_model.py`, `_hydrate_customer` and `_hydrate_handoff` in `db/database.py`, `_fmt_inr` and `_msg` in `services/workflow_engine.py`, `self._client` in `ml/llm_adapter.py`).

**Constants and Identifiers:**
- Use `UPPER_SNAKE_CASE` for module-level configuration, lookup tables, and compiled regexes (`SETTINGS`, `MODELS_DIR`, `SLANG_TYPO_MAP`, `DOMAIN_VOCAB`, `LANGUAGE_NAMES`, `HISTORICAL_TICKETS`). Prefix private module constants with `_` (`_CARD_RE`, `_PAN_RE` in `ml/pii_guard.py`; `_LANGUAGE_MARKERS` in `ml/language.py`).
- Generate domain record IDs in `db/database.py` and `services/workflow_engine.py` using uppercase hex prefixes from `uuid.uuid4().hex`: `CONV-<8>`, `MSG-<10>`, `HO-<8>`, `ALRT-<8>`, `SRV-<8>`, `FB-<8>`, `LBL-<6>`.

## Typing & Imports

**Type Annotations:**
- Begin every Python file with `from __future__ import annotations` (enforced across `app.py`, `config.py`, `db/database.py`, `ml/*.py`, `services/*.py`, `training/train_models.py`, `tests/test_chatbot.py`, `data/seed_data.py`).
- Use PEP 585 built-in generic types (`dict[str, Any]`, `list[str]`, `tuple[str, ...]`) and PEP 604 union syntax (`str | None`, `float | None`) targeting Python 3.13 (`Python 3.13.5` observed).
- Annotate all function/method parameters and return types; skip return annotations only on nested Flask route handlers in `app.py` (which carry `str` parameter hints like `customer_id: str` and return Flask responses).
- Use `dict[str, Any]` for hydrated SQLite rows and API payloads. Although `pydantic>=2.10.0` is listed in `requirements.txt`, no Pydantic models are used anywhere in the codebase.
- Use `# type: ignore[return-value]` sparingly when returning immediately after SQLite `INSERT` + lookup (`db/database.py:324, 489`), and `# type: ignore` on optional external SDK imports (`ml/llm_adapter.py:19`).

**Import Organization:**
1. `from __future__ import annotations`
2. Python standard library imports (alphabetized)
3. Third-party package imports (`flask`, `joblib`, `sklearn.*`, `torch`)
4. Local absolute imports (`config`, `data.*`, `db.*`, `ml.*`, `services.*`)

**Path Setup in Standalone Scripts:**
- Prepend repository root to `sys.path` before importing local packages in executable scripts (`tests/test_chatbot.py:11-13`, `training/train_models.py:9-11`):
```python
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
```

## Code Style & Formatting

**Formatting:**
- Use 4-space indentation, double quotes for strings, and trailing commas on multi-line dicts, lists, and function calls.
- No automated formatter or linter configuration exists (no `pyproject.toml`, `ruff.toml`, `.flake8`, `mypy.ini`, or `.prettierrc`).

**Comments and Docstrings:**
- Write a single-line module docstring at line 1 of every `.py` file.
- Write a single-line class docstring on all repository, service, and ML estimator classes (`SupportDatabase`, `ChatbotOrchestrator`, `IntentClassifier`, `EventBus`). Omit docstrings on `@dataclass` result containers (`ConfidenceAssessment`, `PIIMaskResult`, `SentimentResult`).
- Add concise one-line docstrings on non-trivial public functions/methods (`IntentClassifier.train`, `IntentClassifier.predict`, `detect_language`, `mask_pii`, `analyze_sentiment`, `WorkflowEngine.execute`). Flask route handlers in `app.py` omit docstrings.
- Use `# --- Section Name ---` comments to separate logical sections in large modules (`db/database.py`, `data/seed_data.py`).

## Dataclass & Service Patterns

**Configuration Singleton (`config.py`):**
- Define runtime settings in a `@dataclass` (`Settings`) backed by `os.getenv(...)` defaults and expose a module-level `SETTINGS = Settings()` instance. Create required directories (`MODELS_DIR`, `DATA_DIR`, `ARTIFACTS_DIR`) at import time.

**Result Value Objects:**
- Use `@dataclass` in `ml/` for structured analysis outputs (`ConfidenceAssessment` in `ml/confidence.py`, `PIIMaskResult` in `ml/pii_guard.py`, `SentimentResult` in `ml/sentiment.py`).
- Provide a `.to_dict() -> dict[str, Any]` method on dataclasses serialized into API/DB responses (`ConfidenceAssessment.to_dict`, `SentimentResult.to_dict`).

**Service & Repository Injection:**
- Inject `SupportDatabase` (and optional ML components) through `__init__` rather than instantiating globals inside services (`ChatbotOrchestrator`, `HandoffService`, `ProactiveOutreachEngine`, `SurveyFeedbackService`, `WorkflowEngine`).
- Require keyword-only parameters (`*, ...`) for multi-argument domain methods (`ChatbotOrchestrator.handle_message`, `ResolutionConfidenceScorer.score`, `ResponseAdapter.polish_response`, `HandoffService.escalate_conversation`, `WorkflowEngine.execute`, `SurveyFeedbackService.submit_survey`, `SupportDatabase.update_conversation_state`, `SupportDatabase.update_handoff`).
- Wire all singletons inside the Flask application factory `create_app(db_path: str | None = None, confidence_threshold: float | None = None) -> Flask` in `app.py`.

**SQLite Repository (`db/database.py`):**
- Open short-lived per-operation connections via `@contextmanager def connect()` with `check_same_thread=False`, `sqlite3.Row`, and `PRAGMA foreign_keys = ON`; commit on clean yield and close in `finally`.
- Store structured nested fields in `*_json` TEXT columns and deserialize them in `_hydrate_*` methods (`_hydrate_customer`, `_hydrate_handoff`).

## Error Handling & Logging

**API Input Parsing & Validation (`app.py`):**
- Parse JSON bodies defensively with `data = request.get_json(silent=True) or {}` and coerce/strip required strings (`str(data.get("customer_id", "")).strip()`).
- Catch `(TypeError, ValueError)` around numeric casts (`float(...)`, `int(...)`) and return HTTP `400` (`app.py:48-51`, `app.py:221-224`). Clamp bounded values silently (`confidence_threshold` to `0.30..0.95` in `app.py:52`; `csat_score` to `1..5` in `services/survey_feedback.py:31`).
- Raise `ValueError` in service methods when referenced entities do not exist (`ChatbotOrchestrator.handle_message`, `SurveyFeedbackService.submit_survey`), or return `None` from DB/handoff lookups (`get_customer`, `get_conversation`, `claim_handoff`, `send_agent_reply`). Catch `ValueError` or check falsy returns in `app.py` to respond with HTTP `404`.

**Resilience & Fallbacks:**
- Wrap optional external SDK calls (`google.genai` in `ml/llm_adapter.py:18-23, 61-77`) in `try ... except Exception` so failures silently fall back to local template NLG.
- Guard internal post-conditions with `assert` (`ml/intent_model.py:208`, `services/chatbot_orchestrator.py:105`).
- In `services/event_bus.py`, catch `queue.Full` and evict the oldest queued event so stalled SSE clients do not block publishers.

**Logging:**
- The Python `logging` module is not used anywhere in the codebase. Only CLI entrypoints (`training/train_models.py`, `data/seed_data.py`) emit output via `print(...)`.

## API Payload & Response Conventions

**Routing & HTTP Methods (`app.py`):**
- Register REST endpoints under `/api/*` using Flask 3 method decorators (`@app.get`, `@app.post`).
- Serve the UI at `/` (`render_template("index.html", settings=SETTINGS)`) and Server-Sent Events at `/api/stream` (`mimetype="text/event-stream"`).
- No authentication, authorization, CSRF protection, or rate-limiting middleware is applied to any endpoint.

**Response Shapes:**
- Return `jsonify(...)` with HTTP `200` for all successful `GET` and `POST` operations (including resource creation/mutation routes like `/api/chat` and `/api/surveys`).
- Return uniform error payloads `{"error": "<message>"}` with status `400` (bad/missing input) or `404` (missing customer, conversation, or handoff).
- Wrap list responses in a plural key (`{"customers": [...]}`, `{"handoffs": [...]}`, `{"alerts": [...]}`), single-entity mutations in a singular key (`{"handoff": ...}`, `{"customer": ..., "conversations": ..., "proactive_alerts": ...}`), and `/api/chat`, `/api/health`, `/api/analytics`, `/api/model/retrain` as top-level summary objects.
- Publish real-time SSE events (`chat_message`, `handoff_updated`, `proactive_alert`, `threshold_updated`, `demo_reset`) via `event_bus.publish(...)` whenever state-mutating routes succeed.

---

*Convention analysis: 2026-12-17*
