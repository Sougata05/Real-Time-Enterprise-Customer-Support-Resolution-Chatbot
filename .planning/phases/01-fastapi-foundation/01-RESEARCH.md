# Phase 1: FastAPI Foundation, Versioned Routers & Contracts - Research

**Researched:** 2026-12-17
**Domain:** Python 3.13 / FastAPI / Pydantic v2 / ASGI Middleware / OpenAPI 3.1
**Confidence:** HIGH (codebase shapes and installed runtime verified directly; FastAPI/Starlette patterns cited from `fastapi.tiangolo.com`; PyPI package installability blocked offline and marked for Phase 1 execution)

## Summary

Phase 1 replaces the monolithic Flask HTTP layer (`app.py`, 262 lines) with a modular FastAPI application package (`api/`) mounted under `/api/v1` while keeping `app.py` as a thin Uvicorn entrypoint exposing `create_app(...)` for both ASGI servers (`uvicorn app:application`) and tests. All core ML (`ml/*`), database (`db/database.py`), and domain service classes (`services/*`) remain synchronous and are preserved intact behind FastAPI dependency injection, using sync path operations (`def`, not `async def`) so FastAPI automatically dispatches blocking SQLite and scikit-learn calls onto AnyIO's worker threadpool.

Two critical runtime findings shape the Phase 1 design:
1. **Payload shape asymmetries in existing code:** `ChatbotOrchestrator.handle_message` returns two different dictionary shapes depending on whether the conversation was already escalated (`rag_docs` and `workflow_result` are omitted and `confidence` omits `escalation_reason` and `breakdown`), `get_conversation` leaves `metadata_json` inside each message dict alongside `metadata`, and `list_conversations` returns SQLite `is_proactive` as `0`/`1` `int` without `messages` whereas `get_conversation` casts `is_proactive` to `bool` with `messages`. Designing Pydantic v2 response models with explicit defaults for optional branch keys and `extra="ignore"` (Pydantic v2 default) prevents `ResponseValidationError` at runtime without rewriting `db/` or `services/` in Phase 1.
2. **Pure ASGI middleware over `BaseHTTPMiddleware`:** Because `GET /api/v1/stream` serves Server-Sent Events (`EventBus.stream()`), using Starlette's `BaseHTTPMiddleware` for Request-ID correlation, structured JSON logging, or payload limits would buffer SSE chunks and break `contextvars` propagation `[CITED: github.com/encode/starlette / fastapi.tiangolo.com]`. Writing `RequestContextMiddleware` and `PayloadLimitMiddleware` as pure ASGI middlewares avoids buffering, preserves `contextvars` for `request_id`, and leaves `StreamingResponse` untouched.

**Primary recommendation:** Build a modular `api/` package (`app.py`, `dependencies.py`, `errors.py`, `middleware.py`, `schemas/`, `routers/`) using `fastapi>=0.115.6` (for `httpx 0.28.1` `TestClient` compatibility), `uvicorn[standard]>=0.34.0`, `jinja2>=3.1.0`, and pure ASGI middleware, while migrating `tests/test_chatbot.py` to `TestClient` + `/api/v1/*` and keeping `GET /` + `/static` mounted until Phase 5 updates `static/app.js`.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| API-01 | Replace the Flask entrypoint with a FastAPI application factory (`create_app()`) served via Uvicorn (`app.py` / `api/`), mounted under `/api/v1` routers. | `api/app.py` factory + modular `api/routers/*` mounted with `prefix="/api/v1"`, thin `app.py` exporting `create_app` and `application = create_app()` for Uvicorn (`uvicorn app:application`). |
| API-02 | Define Pydantic v2 request and response schemas for every endpoint so OpenAPI 3.1 (`/docs`, `/redoc`, `/openapi.json`) accurately documents all payloads, query parameters, and response models. | Full runtime audit of `db/database.py` and `services/*.py` dict keys mapped to `api/schemas/*.py` Pydantic v2 `BaseModel` classes with `response_model=...` on every route. |
| API-03 | Enforce a uniform JSON error envelope across all HTTP 4xx/5xx responses (`{"error": {"code": str, "message": str, "details": Any | None, "request_id": str}}`), including validation errors (422) and unhandled exceptions (500). | Domain exceptions (`EntityNotFoundError`, `DomainValidationError`, `AuthorizationError`) + global handlers for `DomainError`, `StarletteHTTPException`, `RequestValidationError`, and `Exception` in `api/errors.py`. |
| API-04 | Add request correlation middleware injecting/echoing `X-Request-ID`, structured JSON request logging, configurable CORS (`CORS_ORIGINS`), and payload size limits. | Pure ASGI `RequestContextMiddleware` (`X-Request-ID` + `contextvars` + JSON access log), pure ASGI `PayloadLimitMiddleware` (`413` envelope), and `CORSMiddleware` configured via `SETTINGS.cors_origins`. |
| API-05 | Add `limit`/`offset` pagination metadata (`items`, `total`, `limit`, `offset`) to all collection endpoints (`GET /api/v1/customers`, `/api/v1/handoffs`, `/api/v1/proactive/alerts`, `/api/v1/kb/docs`, etc.). | Reusable `PaginationParams` dependency + generic `PaginatedResponse[T]` Pydantic v2 schema (`items`, `total`, `limit`, `offset`) applied to all Phase 1 collection endpoints. |
</phase_requirements>

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| HTTP routing, OpenAPI 3.1 contracts, Pydantic v2 validation | API / Backend (`api/routers/*`, `api/schemas/*`) | — | FastAPI owns request/response serialization, status codes, and OpenAPI schema generation. |
| Error envelope & exception mapping | API / Backend (`api/errors.py`) | Domain Services (`services/*`) | Services raise typed domain exceptions (`EntityNotFoundError`, `DomainValidationError`, `AuthorizationError`); `api/errors.py` translates them to HTTP status + `{"error": ...}`. |
| Request correlation (`X-Request-ID`), CORS, payload limits, JSON access logs | API / Backend (`api/middleware.py`) | — | Cross-cutting ASGI middleware wraps all HTTP requests before routing. |
| ML inference, sentiment, RAG, PII masking, workflows | Domain / ML (`ml/*`, `services/*`) | Database (`db/database.py`) | Core domain engines remain decoupled from FastAPI `Request`/`Response` objects for testability and reuse. |
| Optional Web UI shell (`/` and `/static`) | Frontend Server / Static (`api/routers/ui.py`, `templates/`, `static/`) | Browser (`static/app.js`) | Preserved temporarily in Phase 1 behind `SERVE_WEB_UI`; JS consumer migration to `/api/v1` is scoped to Phase 5 (`UI-02`). |

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `fastapi` | `>=0.115.6` | ASGI web framework, `APIRouter`, dependency injection, OpenAPI 3.1 (`/docs`, `/redoc`) | `0.115.6` pairs with Starlette `>=0.41.3,<0.42.0`, which resolves the `httpx 0.28.1` `TestClient` `Client.__init__(app=...)` breaking change `[CITED: github.com/encode/starlette]`. |
| `uvicorn[standard]` | `>=0.34.0` | ASGI server (`httptools`, `watchfiles`, `websockets`, `python-dotenv` extras) | Standard production/dev ASGI server for FastAPI `[CITED: pypi.org/project/uvicorn]`. |
| `pydantic` | `>=2.10.0` (installed `2.13.4`) | Request/response validation and OpenAPI JSON schema generation | Already installed (`2.13.4`) `[VERIFIED: pip show pydantic]`; native FastAPI v2 integration. |
| `jinja2` | `>=3.1.0` (installed `3.1.6`) | `Jinja2Templates` rendering for `GET /` (`templates/index.html`) | Already installed (`3.1.6`) `[VERIFIED: pip show jinja2]`, but previously pulled transitively by `Flask` — must be declared explicitly when `Flask` is removed. |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `httpx` | `>=0.28.1` (installed `0.28.1`) | Underlying HTTP transport for `fastapi.testclient.TestClient` | Required by Starlette/FastAPI `TestClient` `[CITED: fastapi.tiangolo.com]`; already installed (`0.28.1`) `[VERIFIED: pip show httpx]`. |
| `python-dotenv` | `>=1.0.0` | Optional `.env` file loading on startup (`.env.example` exists in repo) | Load `.env` via `load_dotenv()` in `config.py` (or `uvicorn --env-file .env`) so env vars in `.env` take effect automatically `[ASSUMED]`. |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `fastapi>=0.115.6` | Pin `httpx<0.28.0` with older FastAPI | `httpx 0.28.1` is already installed and required by `google-genai 2.10.0` in this environment `[VERIFIED: pip show httpx]`; downgrading `httpx` risks breaking `google-genai`. Use `fastapi>=0.115.6`. |
| Pure ASGI middleware | Starlette `BaseHTTPMiddleware` | `BaseHTTPMiddleware` spawns an inner task that buffers `StreamingResponse` (breaking SSE `/api/v1/stream`) and loses `contextvars` `[CITED: github.com/encode/starlette]`. Pure ASGI middleware is mandatory here. |
| `pydantic-settings` | Extend existing `@dataclass Settings` in `config.py` | Existing `config.py` already uses `@dataclass class Settings` + `SETTINGS = Settings()` imported across `ml/*`, `services/*`, `db/*` `[VERIFIED: config.py:16-61]`. Extending `Settings` avoids churn in non-HTTP modules. |

**Installation (Phase 1 Execution):**
Remove `Flask>=3.1.0` from `requirements.txt` and add:
```text
fastapi>=0.115.6
uvicorn[standard]>=0.34.0
jinja2>=3.1.0
httpx>=0.28.1
python-dotenv>=1.0.0
```
```bash
pip install -r requirements.txt
```

## Package Legitimacy Audit

> **Offline Sandbox Note:** External PyPI queries (`pip index versions`) failed with DNS error (`getaddrinfo failed`) in this research sandbox, and `gsd-tools.cjs` was outside workspace permissions. Version compatibility claims for `fastapi`, `uvicorn[standard]`, and `python-dotenv` were checked via `search_web` against `pypi.org`, `fastapi.tiangolo.com`, and `github.com/encode/uvicorn`; run `pip install` and `gsd_run query package-legitimacy check` during Phase 1 execution on a networked host.

| Package | Registry | Installed Locally | Purpose | Provenance | Disposition |
|---------|----------|-------------------|---------|------------|-------------|
| `fastapi` | PyPI | No (add in Phase 1) | Core ASGI framework | `[CITED: pypi.org/project/fastapi]` | Approved — install `>=0.115.6` |
| `uvicorn[standard]` | PyPI | No (add in Phase 1) | ASGI server | `[CITED: pypi.org/project/uvicorn]` | Approved — install `>=0.34.0` |
| `pydantic` | PyPI | `2.13.4` | Schema validation | `[VERIFIED: pip show pydantic]` | Already installed (`>=2.10.0` in `requirements.txt`) |
| `httpx` | PyPI | `0.28.1` | `TestClient` transport | `[VERIFIED: pip show httpx]` | Already installed — add explicitly to `requirements.txt` |
| `jinja2` | PyPI | `3.1.6` | HTML template rendering | `[VERIFIED: pip show jinja2]` | Already installed via Flask — add explicitly to `requirements.txt` |
| `python-dotenv` | PyPI | No (optional) | `.env` loading | `[CITED: pypi.org/project/python-dotenv]` | Optional — add `>=1.0.0` |

## Exact Runtime Payload Shapes (Service & DB Audit)

Every Pydantic v2 response schema in `api/schemas/` MUST match the exact runtime dictionary keys returned by `db/database.py`, `services/*.py`, and `ml/*.py`.

### 1. Customers & Records (`db/database.py`)
- `list_customers()` (`db/database.py:228-231`) returns `list[dict[str, Any]]` via `_hydrate_customer()`.
- `get_customer(customer_id)` (`db/database.py:233-240`) returns `_hydrate_customer()` or `None`.
- `_hydrate_customer()` (`db/database.py:242-269`) verbatim keys:
  ```python
  {
      "customer_id": row["customer_id"],          # str
      "name": row["name"],                        # str
      "email": row["email"],                      # str
      "industry": row["industry"],                # str ("ecommerce" | "telecom" | "banking")
      "tier": row["tier"],                        # str
      "preferred_language": row["preferred_language"],  # str
      "lifetime_value": row["lifetime_value"],    # float
      "previous_interactions": json.loads(row["previous_interactions_json"]),  # list[str]
      "records": [
          {
              "record_id": rec["record_id"],          # str
              "record_type": rec["record_type"],      # str
              "title": rec["title"],                  # str
              "amount": rec["amount"],                # float
              "status": rec["status"],                # str
              "eta": rec["eta"],                      # str
              "payment_status": rec["payment_status"],# str
              "metadata": json.loads(rec["metadata_json"]),  # dict[str, Any]
          }
          for rec in records
      ],
  }
  ```

### 2. Conversations & Messages (`db/database.py`)
- **`list_conversations(customer_id=...)`** (`db/database.py:348-359`) returns `[dict(r) for r in rows]` directly from `conversations` (`db/database.py:69-83`):
  - Keys: `conversation_id: str`, `customer_id: str`, `industry: str`, `status: str`, `detected_language: str`, `current_intent: str`, `current_confidence: float`, `avg_sentiment: float`, `escalation_reason: str`, `is_proactive: int` (`0` or `1`!), `created_at: str`, `updated_at: str`.
  - **Important:** `list_conversations` returns `is_proactive` as **`int`** (`0`/`1`) and **omits `messages`**. Pydantic v2's `bool` field coerces `0`/`1` to `False`/`True` automatically (`is_proactive: bool = False`), and `ConversationSummarySchema` (without `messages`) should be used in `CustomerContextResponse.conversations` while `ConversationDetailSchema` (with `messages: list[MessageSchema]`) is used in `GET /api/v1/conversations/{conversation_id}`.
- **`get_conversation(conversation_id)`** (`db/database.py:326-346`) converts `data["is_proactive"] = bool(data["is_proactive"])` and adds `data["messages"]`:
  ```python
  data["messages"] = [
      {
          **dict(m),
          "metadata": json.loads(m["metadata_json"]),
      }
      for m in msgs
  ]
  ```
  - **Important:** `**dict(m)` contains `"metadata_json": str` alongside `"metadata": dict[str, Any]`, whereas `add_message()` (`db/database.py:404-417`) returns `{message_id, conversation_id, sender, text, language, intent, confidence, sentiment_score, anger_score, tone_used, metadata, created_at}` **without** `metadata_json`. Because Pydantic v2 defaults to `extra="ignore"`, defining `MessageSchema` with those 12 fields automatically drops `metadata_json` cleanly from API responses!

### 3. Chat Turn (`ChatbotOrchestrator.handle_message`)
- **Critical Asymmetry (`services/chatbot_orchestrator.py:137-152` vs `263-280`):**
  - **Branch A — Already-escalated conversation (`updated_conv["status"] == "escalated"`, lines `137-152`):**
    ```python
    return {
        "conversation_id": conv_id,
        "status": "escalated",
        "language": detected_lang,
        "language_name": LANGUAGE_NAMES.get(detected_lang, detected_lang),
        "intent": intent_result,
        "sentiment": sentiment.to_dict(),
        "sentiment_trajectory": trajectory,
        "confidence": {"score": updated_conv["current_confidence"], "threshold": self.scorer.threshold, "should_escalate": True},
        "user_message": user_msg,
        "bot_message": bot_msg,
        "handoff": existing_ho,
        "pii_redactions": pii_result.redactions,
        "trigger_survey": False,
        "backend": self.adapter.active_backend,
    }
    ```
    Notice Branch A **omits** `rag_docs` and `workflow_result`, and `confidence` **omits** `escalation_reason` and `breakdown`.
  - **Branch B — Standard turn (lines `263-280`):**
    Includes all keys above PLUS:
    - `confidence`: `assessment.to_dict()` (`score`, `threshold`, `should_escalate`, `escalation_reason`, `breakdown`) (`ml/confidence.py:22-29`)
    - `rag_docs`: `list[dict]` (`doc_id`, `title`, `content`, `intent`, `industry`, `similarity`, `workflow`) (`ml/rag_engine.py:50-60`)
    - `workflow_result`: `None` (if escalated) or `{"resolved": bool, "action_taken": str, "record_id": str, "summary": str}` (`services/workflow_engine.py:82, 253-258`)
  - **Nested sub-shapes:**
    - `intent` (`ml/intent_model.py:214-222`): `intent: str`, `probability: float`, `normalized_text: str`, `top_candidates: list[{"intent": str, "probability": float}]`.
    - `sentiment` (`ml/sentiment.py:118-124`): `sentiment_score: float`, `anger_score: float`, `urgency_score: float`, `label: str`, `recommended_tone: str`.
    - `sentiment_trajectory` (`ml/sentiment.py:222-228`): `scores: list[float]`, `latest_sentiment: float`, `avg_sentiment: float`, `peak_anger: float`, `trajectory: str`.
    - `confidence.breakdown` (`ml/confidence.py:129-139`): `raw_intent_probability: float`, `intent_certainty: float`, `top2_margin: float`, `rag_similarity: float`, `context_grounding: float`, `autonomous_eligible: bool`, `risk_level: str`, `anger_score: float`, `penalty_applied: float`.
  - **Schema requirement:** In `ConfidenceAssessmentSchema`, `escalation_reason: str = ""` and `breakdown: dict[str, Any] = Field(default_factory=dict)` MUST have defaults. In `ChatResponse`, `rag_docs: list[RagDocSchema] = Field(default_factory=list)` and `workflow_result: WorkflowResultSchema | None = None` MUST have defaults.

### 4. Handoffs (`db/database.py`, `services/handoff_service.py`)
- `list_handoffs(status=...)` (`db/database.py:506-517`), `get_handoff` (`491-496`), `get_handoff_by_conversation` (`498-504`), `claim_handoff` (`services/handoff_service.py:94-99`), and `send_agent_reply` (`services/handoff_service.py:101-160`) all return `_hydrate_handoff()` (`db/database.py:550-569`) or `None`:
  - `handoff_id: str`, `conversation_id: str`, `customer_id: str`, `status: str`, `priority: str`, `assigned_agent: str`, `issue_classification: str`, `confidence_score: float`, `confidence_breakdown: dict[str, Any]`, `sentiment_summary: SentimentTrajectorySchema`, `customer_profile: CustomerSchema`, `transcript: list[TranscriptEntrySchema]`, `suggested_resolution: str`, `draft_agent_reply: str`, `resolution_notes: str`, `created_at: str`, `updated_at: str`.
  - `transcript` items (`services/handoff_service.py:59-68, 142-151`): `sender: str`, `text: str`, `language: str`, `sentiment_score: float`, `anger_score: float`, `created_at: str`.

### 5. Proactive Alerts (`db/database.py`, `services/proactive_outreach.py`)
- `list_proactive_alerts(customer_id=...)` (`db/database.py:606-617`) and `ProactiveOutreachEngine.scan_and_notify(...)` (`services/proactive_outreach.py:18-102`) return `list[dict[str, Any]]` with exact `proactive_alerts` columns (`db/database.py:122-134`):
  - `alert_id: str`, `customer_id: str`, `record_id: str`, `issue_type: str`, `severity: str`, `language: str`, `outreach_message: str`, `conversation_id: str`, `status: str`, `created_at: str`.

### 6. Surveys, Feedback, Analytics & Retraining (`db/database.py`, `services/survey_feedback.py`)
- `SurveyFeedbackService.submit_survey(...)` (`services/survey_feedback.py:58-61`):
  `{"survey": <save_survey>, "feedback_recorded": <add_feedback_record | None>}`
  - `save_survey` (`db/database.py:640-643`): `survey_id: str`, `conversation_id: str`, `customer_id: str`, `csat_score: int`, `resolved_confirmed: bool`, `comment: str`, `created_at: str`.
  - `add_feedback_record` / `list_feedback_records` (`db/database.py:665-676`): `feedback_id: str`, `conversation_id: str`, `user_text: str`, `predicted_intent: str`, `corrected_intent: str`, `csat_score: int`, `used_in_training: int` (`0`/`1` coerced to `bool`), `created_at: str`.
- `SurveyFeedbackService.retrain_from_feedback()` (`services/survey_feedback.py:71-74`):
  `{"newly_incorporated": int, "model_stats": <IntentClassifier.train stats>}`
  - `model_stats` (`ml/intent_model.py:191-198`): `total_samples: int`, `base_historical_samples: int`, `feedback_samples_incorporated: int`, `num_intents: int`, `train_accuracy: float`, `cv_accuracy: float`.
- `db.get_analytics_summary()` (`db/database.py:715-728`):
  `total_conversations: int`, `autonomous_resolved: int`, `escalated_conversations: int`, `autonomous_resolution_rate: float`, `pending_handoffs: int`, `proactive_outreach_count: int`, `avg_csat: float | None`, `survey_count: int`, `feedback_total: int`, `feedback_pending_retrain: int`, `languages: dict[str, int]`, `industries: dict[str, int]`.

### 7. Health, Threshold & Demo Reset (`app.py`)
- `GET /api/v1/health` (`app.py:66-75`): `status: str`, `app_name: str`, `confidence_threshold: float`, `backend: str`, `model_stats: ModelStatsSchema`, `industries: dict[str, dict[str, str]]`, `supported_languages: list[str]`.
- `POST /api/v1/settings/threshold` (`app.py:55`): `confidence_threshold: float`.
- `POST /api/v1/demo/reset` (`app.py:61`): `status: str`, `customers: list[CustomerSchema]`.

## Architecture Patterns

### System Architecture Diagram

```text
Client / TestClient
   │
   ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ ASGI Middleware Stack (Outermost -> Innermost)                          │
│  1. CORSMiddleware (CORS_ORIGINS, methods, headers, exposes X-Request-ID│
│  2. RequestContextMiddleware (pure ASGI: X-Request-ID, contextvars,     │
│     structured JSON request/response log, duration_ms)                  │
│  3. PayloadLimitMiddleware (pure ASGI: Content-Length & chunked byte cap│
│     -> 413 JSON error envelope)                                       │
└─────────────────────────────────────────────────────────────────────────┘
   │
   ├──► Exception Handlers (api/errors.py)
   │      • DomainError (EntityNotFoundError=404, DomainValidationError=400/422,
   │        AuthorizationError=403)
   │      • StarletteHTTPException (4xx/5xx)
   │      • RequestValidationError (422)
   │      • Exception (500) -> {"error": {code, message, details, request_id}}
   │
   ├──► UI Router (optional, SERVE_WEB_UI=true): GET /, /static/*
   │
   └──► /api/v1 Routers (api/routers/*) + Depends(api/dependencies.py)
          │
          ▼  (sync def routes -> FastAPI AnyIO threadpool)
        Services & ML Singletons on app.state
          • ChatbotOrchestrator • HandoffService • ProactiveOutreachEngine
          • SurveyFeedbackService • IntentClassifier • EventBus
          │
          ▼
        SupportDatabase (SQLite)
```

### Recommended `api/` Module Layout & Thin `app.py`

```text
app.py                          # Thin Uvicorn entrypoint: re-exports create_app() and defines `application = create_app()`
config.py                       # Extended Settings (cors_origins, max_request_bytes, serve_web_ui, log_level)
api/
├── __init__.py                 # Exports create_app
├── app.py                      # FastAPI factory create_app(db_path=None, confidence_threshold=None, model_path=None)
├── dependencies.py             # FastAPI Depends(...) getters reading from request.app.state + PaginationParams
├── errors.py                   # Domain exceptions + global exception handlers returning ErrorEnvelope
├── middleware.py               # Pure ASGI RequestContextMiddleware, PayloadLimitMiddleware, contextvars request_id
├── schemas/
│   ├── __init__.py
│   ├── common.py               # ErrorDetail, ErrorEnvelope, PaginatedResponse[T], PaginationParams
│   ├── chat.py                 # ChatRequest, ChatResponse, IntentSchema, SentimentSchema, ConfidenceSchema, RagDocSchema, WorkflowResultSchema
│   ├── customer.py             # CustomerRecordSchema, CustomerSchema, CustomerContextResponse, ConversationSummarySchema, ConversationDetailSchema, MessageSchema
│   ├── handoff.py              # HandoffSchema, HandoffClaimRequest, HandoffReplyRequest, HandoffResponse, TranscriptEntrySchema
│   ├── proactive.py            # ProactiveAlertSchema, ProactiveScanRequest, ProactiveScanResponse
│   ├── survey.py               # SurveyRequest, SurveySchema, FeedbackRecordSchema, SurveyResponse, RetrainResponse, ModelStatsSchema
│   └── system.py               # HealthResponse, ThresholdUpdateRequest, ThresholdUpdateResponse, AnalyticsResponse, DemoResetResponse
└── routers/
    ├── __init__.py             # Aggregates all v1 routers under /api/v1
    ├── system.py               # GET /api/v1/health, POST /api/v1/settings/threshold, POST /api/v1/demo/reset, GET /api/v1/analytics
    ├── customers.py            # GET /api/v1/customers, GET /api/v1/customers/{customer_id}, GET /api/v1/conversations/{conversation_id}
    ├── chat.py                 # POST /api/v1/chat
    ├── handoffs.py             # GET /api/v1/handoffs, POST /api/v1/handoffs/{handoff_id}/claim, POST /api/v1/handoffs/{handoff_id}/reply
    ├── proactive.py            # GET /api/v1/proactive/alerts, POST /api/v1/proactive/scan
    ├── surveys.py              # POST /api/v1/surveys, POST /api/v1/model/retrain
    └── stream.py               # GET /api/v1/stream (SSE StreamingResponse)
```

- **State ownership (`app.state`):** Store `db`, `intent_clf`, `orchestrator`, `proactive_engine`, `handoff_service`, `survey_service`, and `event_bus` on `app.state` inside `create_app(...)`, NOT as module-level globals. `api/dependencies.py` reads `request.app.state.<service>` via `Request`, enabling clean per-test app isolation and future Phase 2 auth/dependency overrides via `app.dependency_overrides`.
- **Entrypoint (`app.py`):**
  ```python
  from api.app import create_app

  application = create_app()

  if __name__ == "__main__":
      import uvicorn
      from config import SETTINGS

      uvicorn.run("app:application", host=SETTINGS.host, port=SETTINGS.port, reload=SETTINGS.debug)
  ```
  Preserving `from app import create_app` keeps existing imports (`tests/test_chatbot.py:15`) unbroken.

### Error Envelope & Domain Exceptions (`api/errors.py`)

Standardized error envelope (`API-03`):
```json
{
  "error": {
    "code": "ENTITY_NOT_FOUND",
    "message": "Customer CUST-999 not found",
    "details": null,
    "request_id": "a1b2c3d4e5f6..."
  }
}
```
Define a small hierarchy in `api/errors.py`:
- `DomainError(Exception)`: base with `status_code: int`, `code: str`, `message: str`, `details: Any | None = None`.
  - `EntityNotFoundError(DomainError)` -> default `status_code = 404`, `code = "ENTITY_NOT_FOUND"`
  - `DomainValidationError(DomainError)` -> default `status_code = 400`, `code = "VALIDATION_ERROR"` (or `422`)
  - `AuthorizationError(DomainError)` -> default `status_code = 403`, `code = "FORBIDDEN"` (ready for Phase 2 RBAC)
- Register **four** exception handlers on `app` in `register_exception_handlers(app)`:
  1. `@app.exception_handler(DomainError)` -> `JSONResponse(status_code=exc.status_code, content=error_envelope(...))`
  2. `@app.exception_handler(StarletteHTTPException)` -> catches both `fastapi.HTTPException` and Starlette routing errors (`404 Not Found` for unknown paths, `405 Method Not Allowed`) `[CITED: fastapi.tiangolo.com]`. Maps status code to stable machine code (`400 -> "BAD_REQUEST"`, `401 -> "UNAUTHORIZED"`, `403 -> "FORBIDDEN"`, `404 -> "NOT_FOUND"`, `405 -> "METHOD_NOT_ALLOWED"`, `413 -> "PAYLOAD_TOO_LARGE"`, fallback `f"HTTP_{exc.status_code}"`).
  3. `@app.exception_handler(RequestValidationError)` -> returns `422` with `code="REQUEST_VALIDATION_ERROR"`, `message="Request validation failed"`, and `details=[{"loc": list(err["loc"]), "message": err["msg"], "type": err["type"]} for err in exc.errors()]` (make sure `details` is JSON-serializable — Pydantic v2 `err.get("ctx")` can contain raw `Exception` objects in custom validators, so omit or stringify `ctx`).
  4. `@app.exception_handler(Exception)` -> logs traceback with `request_id` and returns `500` with `code="INTERNAL_SERVER_ERROR"`, `message="An unexpected internal error occurred"`, `details=None` (never leak stack traces or SQL strings in `500` payloads).
- **Important (`request_id` in handlers):** Read `request_id` from `getattr(request.state, "request_id", None) or get_request_id()` (`contextvars.ContextVar`), and ensure `X-Request-ID` header is also attached to error responses (pure ASGI `RequestContextMiddleware` injects `X-Request-ID` on `http.response.start` for ALL responses including 4xx/5xx!).

### Middleware Stack (`api/middleware.py`)

1. **`RequestContextMiddleware` (Pure ASGI):**
   - Extracts incoming `X-Request-ID` header (sanitized: non-empty ASCII, max 128 chars; otherwise generates `uuid.uuid4().hex`).
   - Stores `request_id` in BOTH `scope.setdefault("state", {})["request_id"] = request_id` (accessible as `request.state.request_id`) AND a `contextvars.ContextVar` (accessible in logs and exception handlers).
   - Wraps `send` to append `(b"x-request-id", request_id.encode("latin-1"))` on `http.response.start` (deduplicating if already present).
   - Measures `time.perf_counter()` duration and emits a structured single-line JSON log record via Python `logging` (`timestamp`, `level`, `event="http_request"`, `request_id`, `method`, `path`, `status_code`, `duration_ms`, `client_ip`).
2. **`PayloadLimitMiddleware` (Pure ASGI):**
   - Reads `max_bytes: int` (e.g., `SETTINGS.max_request_bytes`, default `1_048_576` = 1 MiB).
   - Checks `Content-Length` header first (if valid int `> max_bytes`, immediately responds `413` with the standard `{"error": {"code": "PAYLOAD_TOO_LARGE", ...}}` envelope and `X-Request-ID` without reading the body).
   - Also wraps `receive` for chunked requests without `Content-Length`, accumulating `len(message.get("body", b""))`; if exceeded before the handler runs or during streaming, raises/returns `413` JSON error envelope (if response has not yet started).
3. **`CORSMiddleware` (Starlette/FastAPI built-in):**
   - Registered **last** via `app.add_middleware(CORSMiddleware, ...)` so it is **outermost** in Starlette's middleware stack (in Starlette, `add_middleware` wraps the existing app, so the LAST `add_middleware` call executes FIRST on incoming requests and LAST on outgoing responses!).
   - Putting `CORSMiddleware` outermost ensures preflight `OPTIONS` requests short-circuit immediately and even `413` from `PayloadLimitMiddleware` or `500` from `ExceptionMiddleware` receives `Access-Control-Allow-*` headers!
   - Config in `config.py`: `cors_origins: list[str]` parsed from `CORS_ORIGINS` env var (comma-separated, default `["http://127.0.0.1:5050", "http://localhost:5050", "http://localhost:3000"]`). Set `expose_headers=["X-Request-ID"]`.

### Pagination Contract (`API-05`)

- **Query dependency (`PaginationParams`):**
  - `limit: int = Query(default=20, ge=1, le=100, description="Maximum items per page")`
  - `offset: int = Query(default=0, ge=0, description="Number of items to skip")`
- **Generic Response Schema (`PaginatedResponse[T]`):**
  ```python
  class PaginatedResponse(BaseModel, Generic[T]):
      items: list[T]
      total: int
      limit: int
      offset: int
  ```
- **Phase 1 Collection Endpoints using `PaginatedResponse[T]`:**
  - `GET /api/v1/customers` -> `PaginatedResponse[CustomerSchema]`
  - `GET /api/v1/handoffs` -> `PaginatedResponse[HandoffSchema]` (with optional `status: str | None = Query(default=None)`)
  - `GET /api/v1/proactive/alerts` -> `PaginatedResponse[ProactiveAlertSchema]` (with optional `customer_id: str | None = Query(default=None)`)
- Note: Keep `GET /api/v1/customers/{customer_id}` returning `CustomerContextResponse` (`customer`, `conversations`, `proactive_alerts`) and `GET /api/v1/analytics` returning `AnalyticsResponse` (`summary`, `model_stats`, `confidence_threshold`, `feedback_records`), or paginate `feedback_records` only if desired — wait: `API-05` explicitly names collection endpoints (`GET /api/v1/customers`, `/api/v1/handoffs`, `/api/v1/proactive/alerts`, `/api/v1/kb/docs`, etc.). Slicing in Python (`items = all_rows[offset : offset + limit]`, `total = len(all_rows)`) in Phase 1 avoids premature SQL churn in `db/database.py` (which Phase 3 hardens with indexes and SQL `LIMIT`/`OFFSET`).

### Temporary UI & Legacy Route Compatibility

- Keep `GET /` (returning `Jinja2Templates(directory=str(BASE_DIR / "templates")).TemplateResponse(request=request, name="index.html", context={"settings": SETTINGS})`) and `app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")` active in Phase 1, gated by `SETTINGS.serve_web_ui` (default `True`). Exclude `GET /` from OpenAPI schema (`include_in_schema=False`) so `/docs` remains clean API documentation.
- **Do NOT duplicate unversioned `/api/*` endpoints** with legacy Flask response shapes (`{"customers": [...]}` / `{"error": "..."}`) in Phase 1 — `API-01`, `API-03`, and `API-05` mandate `/api/v1` + the new error and pagination contracts. `static/app.js` currently fetches `/api/*` (`static/app.js:90-891`) and is explicitly scheduled to be updated to `/api/v1/*` in Phase 5 (`UI-02`).
- **Existing tests (`tests/test_chatbot.py`):** Currently calls `self.app.test_client()` (Flask-only) and `res.get_json()` against `/api/*`. Because `API-01` replaces Flask `create_app()` with FastAPI `create_app()`, `tests/test_chatbot.py` MUST be updated (or paired with a `TestClient` migration in Phase 1) to use `from fastapi.testclient import TestClient`, `res.json()`, and `/api/v1/*` (including `res.json()["items"]` on `GET /api/v1/handoffs`) so `python -m unittest discover -s tests -v` continues passing after Phase 1.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| OpenAPI schema & JSON validation | Manual dict `.get()` / `float()` / `int()` parsing (`app.py:47-51, 113-119, 217-227`) | FastAPI + Pydantic v2 `BaseModel` + `Field(...)` | Automatic 422 validation, type coercion, and live `/docs` & `/openapi.json`. |
| CORS headers & preflight `OPTIONS` | Manual `Access-Control-*` response headers | `fastapi.middleware.cors.CORSMiddleware` | Handles preflight caching, origin matching, `Vary: Origin`, and `expose_headers`. |
| Static asset & template serving | Custom `open("static/...")` file readers | `fastapi.staticfiles.StaticFiles` + `fastapi.templating.Jinja2Templates` | Built-in MIME types, ETag/304 caching, path traversal protection. |
| HTTP test harness | Custom ASGI mock `scope`/`receive`/`send` caller | `fastapi.testclient.TestClient` (backed by `httpx`) | Full ASGI lifespan, middleware, exception handler, and streaming test support. |

## Common Pitfalls & Subtle Risks

1. **`EventBus.stream()` sync generator in `GET /api/v1/stream` (Phase 1 -> Phase 4 bridge):**
   - `services/event_bus.py:42-53` uses a blocking `threading.Lock` + `queue.Queue.get(timeout=15.0)` inside a synchronous `Iterator[str]`.
   - FastAPI's `StreamingResponse(event_bus.stream(), media_type="text/event-stream")` supports sync iterators by iterating them in AnyIO's worker threadpool (`40` default threads). That works for single-client/low-concurrency Phase 1, **provided** you do NOT use `BaseHTTPMiddleware` (which buffers streams) and **provided** you note that multiple concurrent idle SSE tabs consume 1 threadpool thread each until Phase 4 (`RT-01`) upgrades `EventBus` to `asyncio.Queue`.
   - **Test pitfall:** Calling `TestClient.get("/api/v1/stream")` without `with client.stream("GET", "/api/v1/stream") as r:` blocks forever because `EventBus.stream()` is an infinite loop (`while True`).

2. **`create_app(db_path=..., confidence_threshold=...)` signature compatibility:**
   - `tests/test_chatbot.py:26` calls `create_app(db_path=str(self.db_path), confidence_threshold=0.65)`.
   - The new `api/app.py:create_app` MUST preserve `db_path: str | Path | None = None, confidence_threshold: float | None = None` as the first two parameters (with `model_path: str | Path | None = None` as an optional 3rd parameter).

3. **`IntentClassifier` & `seed_if_empty` shared filesystem side effects in tests:**
   - `IntentClassifier()` defaults to `MODEL_PATH = MODELS_DIR / "intent_pipeline.joblib"` (`ml/intent_model.py:21, 144`). Calling `POST /api/v1/model/retrain` in tests overwrites the repo's shared `artifacts/models/intent_pipeline.joblib` unless `create_app(..., model_path=...)` passes an isolated temp path!
   - `SupportDatabase.seed_if_empty()` (`db/database.py:161`) unconditionally calls `export_training_artifacts()`, writing `data/historical_tickets.jsonl`, `data/product_docs.json`, and `data/resolution_workflows.json` on every fresh DB init. Keep this behavior documented so planners don't expect zero repo file touches during tests unless refactored later.

4. **Sync (`def`) vs Async (`async def`) route handlers:**
   - `SupportDatabase` uses blocking `sqlite3.connect(...)` (`db/database.py:32`) and `IntentClassifier` / `KnowledgeRetriever` run CPU-bound `scikit-learn` matrix operations. Declaring those endpoints `async def` would block the Uvicorn asyncio event loop and stall concurrent requests/SSE heartbeats. Declare all DB/ML route handlers as plain **`def`** so FastAPI executes them in the threadpool.

5. **`Starlette` + `httpx 0.28.1` `TestClient` mismatch:**
   - `httpx 0.28.1` is already installed `[VERIFIED: pip show httpx]`. Older Starlette (`<0.41.3`) crashes in `TestClient(app)` with `TypeError: Client.__init__() got an unexpected keyword argument 'app'` `[CITED: github.com/encode/starlette]`. Requiring `fastapi>=0.115.6` ensures `starlette>=0.41.3` is installed.

6. **`RequestValidationError` JSON serialization of `ctx`:**
   - In Pydantic v2, custom field validators raising `ValueError` produce `error["ctx"] = {"error": ValueError(...)}` inside `exc.errors()`. Passing `exc.errors()` directly into `JSONResponse` fails with `TypeError: Object of type ValueError is not JSON serializable`. Always sanitize validation details to `[{"loc": list(e["loc"]), "message": str(e["msg"]), "type": str(e["type"])}]`.

7. **Middleware execution order in Starlette/FastAPI:**
   - `app.add_middleware(...)` wraps `app` like an onion: the **last** middleware added runs **first** on requests. Register `PayloadLimitMiddleware` -> `RequestContextMiddleware` -> `CORSMiddleware` (last) so CORS headers and `X-Request-ID` appear even on `413` and `500` responses.

8. **Explicit `jinja2` dependency after removing `Flask`:**
   - `templates/index.html` uses `{{ settings.app_name }}` and `{{ settings.confidence_threshold }}` (`templates/index.html:6, 29, 45, 47, 176, 181`). Removing `Flask` from `requirements.txt` removes the transitive `Jinja2` requirement; add `jinja2>=3.1.0` explicitly.

## Code Examples

### Pure ASGI `RequestContextMiddleware` (SSE-safe + `contextvars`)
```python
from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
logger = logging.getLogger("resolveai.api")


def get_request_id() -> str:
    return request_id_ctx.get()


class RequestContextMiddleware:
    """Pure ASGI middleware for X-Request-ID correlation and structured JSON request logging."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_rid = headers.get(b"x-request-id", b"").decode("latin-1").strip()
        rid = raw_rid if (raw_rid and len(raw_rid) <= 128 and raw_rid.isascii()) else uuid.uuid4().hex

        scope.setdefault("state", {})["request_id"] = rid
        token = request_id_ctx.set(rid)
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                resp_headers.append((b"x-request-id", rid.encode("latin-1")))
                message["headers"] = resp_headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            client = scope.get("client")
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": rid,
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                        "client_ip": client[0] if client else None,
                    }
                )
            )
            request_id_ctx.reset(token)
```

### Standardized Error Envelope & Handlers (`api/errors.py`)
```python
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.middleware import get_request_id


class DomainError(Exception):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "DOMAIN_ERROR", details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class EntityNotFoundError(DomainError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, status_code=404, code="ENTITY_NOT_FOUND", details=details)


class DomainValidationError(DomainError):
    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, status_code=400, code="DOMAIN_VALIDATION_ERROR", details=details)


class AuthorizationError(DomainError):
    def __init__(self, message: str = "Forbidden", *, details: Any = None) -> None:
        super().__init__(message, status_code=403, code="FORBIDDEN", details=details)


def build_error_payload(request: Request, *, code: str, message: str, details: Any = None) -> dict[str, Any]:
    rid = getattr(request.state, "request_id", None) or get_request_id()
    return {"error": {"code": code, "message": message, "details": details, "request_id": rid}}
```

## State of the Art

| Old Approach (`app.py` Flask) | Current Approach (`api/` FastAPI) | Impact |
|-------------------------------|-----------------------------------|--------|
| Flask 3.1.1 WSGI + `jsonify(...)` + manual `request.get_json(silent=True)` | FastAPI ASGI + Pydantic v2 `BaseModel` + `APIRouter` under `/api/v1` | Automatic request validation, OpenAPI 3.1 `/docs` & `/redoc`, typed responses. |
| Ad-hoc `{"error": str}` (400/404) + Flask HTML 500 pages | Uniform `{"error": {"code", "message", "details", "request_id"}}` across 4xx/5xx | Predictable client error handling and log correlation via `X-Request-ID`. |
| Unbounded list JSON (`{"customers": [...]}`) | `PaginatedResponse[T]` (`items`, `total`, `limit`, `offset`) | Consistent pagination contract across collection endpoints (`API-05`). |

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Runtime | ✓ | `3.13.5` | — |
| `pydantic` | `api/schemas/*` | ✓ | `2.13.4` | — |
| `httpx` | `TestClient` | ✓ | `0.28.1` | — |
| `jinja2` | `GET /` template | ✓ | `3.1.6` | — |
| `fastapi` | ASGI framework | ✗ | — | Install `fastapi>=0.115.6` during Phase 1 Wave 0 |
| `uvicorn` | ASGI server | ✗ | — | Install `uvicorn[standard]>=0.34.0` during Phase 1 Wave 0 |
| `python-dotenv` | `.env` auto-load | ✗ | — | Optional; `os.getenv` works without it |

**Missing dependencies with no fallback:**
- `fastapi` and `uvicorn[standard]` must be installed before running the FastAPI app or `TestClient` tests (requires networked `pip install` during Phase 1 execution).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | Python stdlib `unittest` (`unittest.TestCase`) |
| Config file | None (discovered via `tests/` directory) |
| Quick run command | `python -m unittest tests.test_chatbot -v` |
| Full suite command | `python -m unittest discover -s tests -v` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| API-01 | `create_app()` returns FastAPI app, `/api/v1/*` routes & `GET /` + `/static` respond | integration | `python -m unittest tests.test_api_v1 -v` | ❌ Wave 0 (`tests/test_api_v1.py`) + migrate `tests/test_chatbot.py` |
| API-02 | `/openapi.json` & `/docs` generate valid OpenAPI 3.1 schemas for all v1 endpoints | integration | `python -m unittest tests.test_api_v1 -v` | ❌ Wave 0 |
| API-03 | `400`/`404`/`422`/`500` return uniform `{"error": {"code", "message", "details", "request_id"}}` | integration | `python -m unittest tests.test_api_v1 -v` | ❌ Wave 0 |
| API-04 | `X-Request-ID` echoed/generated, CORS headers returned, >max payload returns `413` envelope | integration | `python -m unittest tests.test_api_v1 -v` | ❌ Wave 0 |
| API-05 | `GET /api/v1/customers`, `/handoffs`, `/proactive/alerts` return `items`, `total`, `limit`, `offset` | integration | `python -m unittest tests.test_api_v1 -v` | ❌ Wave 0 |

### Wave 0 Gaps
- [ ] Install `fastapi>=0.115.6` and `uvicorn[standard]>=0.34.0` (and add `jinja2>=3.1.0`, `httpx>=0.28.1`, optional `python-dotenv>=1.0.0` to `requirements.txt`).
- [ ] Migrate `tests/test_chatbot.py` from `self.app.test_client()` / `.get_json()` / `/api/*` to `fastapi.testclient.TestClient` / `.json()` / `/api/v1/*` (preserving all 9 behavioral test flows).
- [ ] Add `tests/test_api_v1.py` covering OpenAPI schema (`/openapi.json`, `/docs`), error envelopes (`400`, `404`, `422`, `413`, `500`), `X-Request-ID`, CORS preflight, pagination (`limit`/`offset`/`total`/`items`), `GET /`, and SSE stream initial event.

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | Deferred (Phase 2) | `SEC-01` API key auth added in Phase 2; Phase 1 scaffolds `AuthorizationError` (`403`). |
| V3 Session Management | No | Stateless REST API (`Authorization` / `X-API-Key` in Phase 2). |
| V4 Access Control | Deferred (Phase 2) | `SEC-02`/`SEC-03` RBAC scopes & ownership checks added in Phase 2. |
| V5 Input Validation | Yes (Phase 1) | Strict Pydantic v2 request models (`min_length`, `ge`/`le`, `ConfigDict`), `PayloadLimitMiddleware` (`413`). |
| V6 Cryptography | No (Phase 1) | Phase 2 hashes API keys; Phase 4 signs webhooks. |

### Known Threat Patterns for FastAPI Foundation

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Stack trace / SQL detail leakage on 500 errors | Information Disclosure | Global `Exception` handler returns generic message + `request_id`; full tracebacks go to server logs only. |
| Oversized JSON body memory exhaustion (DoS) | Denial of Service | Pure ASGI `PayloadLimitMiddleware` enforcing `Content-Length` + streaming byte cap -> `413`. |
| Overly permissive CORS with credentials | Elevation of Privilege / CSRF | Explicit `CORS_ORIGINS` allowlist in `config.py` (never wildcard `*` with `allow_credentials=True`). |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `uvicorn[standard]>=0.34.0` and `python-dotenv>=1.0.0` are clean and installable from PyPI on the execution host | Standard Stack / Package Legitimacy | Low — well-established packages; Phase 1 `pip install` will verify live PyPI resolution. |
| A2 | Adding `load_dotenv()` in `config.py` is desired so `.env.example` / `.env` works automatically | Standard Stack | Low — `python-dotenv` is explicitly optional; omitting `load_dotenv()` falls back to shell env vars. |

## Open Questions

1. **Threshold clamping vs strict 422 validation on `POST /api/v1/settings/threshold`:**
   - What we know: `app.py:52` silently clamps `confidence_threshold` to `[0.30, 0.95]`, while `tests/test_chatbot.py:229` only tests `0.92` (within range).
   - Recommendation: Keep clamping `[0.30, 0.95]` on finite floats (rejecting non-numeric / NaN / Inf with Pydantic `422`) in Phase 1 so existing behavior is preserved, or enforce `Field(ge=0.30, le=0.95)` if strict validation is preferred (easy to tighten in Phase 3 `PATCH /api/v1/settings`).

## Sources

### Primary (HIGH confidence)
- Repository source files inspected directly via `Read`: `app.py:1-262`, `config.py:1-64`, `requirements.txt:1-9`, `db/database.py:1-728`, `services/chatbot_orchestrator.py:1-280`, `services/handoff_service.py:1-160`, `services/proactive_outreach.py:1-102`, `services/survey_feedback.py:1-74`, `services/event_bus.py:1-53`, `services/workflow_engine.py:1-261`, `ml/intent_model.py:1-222`, `ml/sentiment.py:1-228`, `ml/confidence.py:1-140`, `ml/rag_engine.py:1-61`, `ml/llm_adapter.py:1-79`, `ml/pii_guard.py:1-62`, `ml/language.py:1-60`, `data/seed_data.py:1-350`, `templates/index.html:1-40`, `static/app.js:1-120`, `tests/test_chatbot.py:1-252`.
- Local environment inspection via `pip show`: `pydantic 2.13.4`, `httpx 0.28.1`, `Jinja2 3.1.6`, `Flask 3.1.1`, `Python 3.13.5`.

### Secondary (MEDIUM confidence)
- `fastapi.tiangolo.com` (via `search_web`): `StarletteHTTPException` + `RequestValidationError` handlers, `Jinja2Templates.TemplateResponse(request=..., name=..., context=...)`, `StaticFiles`, `CORSMiddleware`, `APIRouter`, `StreamingResponse`.
- `github.com/encode/starlette` & `github.com/encode/uvicorn` (via `search_web`): `BaseHTTPMiddleware` SSE buffering / `contextvars` behavior, `starlette>=0.41.3` (`fastapi>=0.115.6`) `httpx 0.28` compatibility, `uvicorn` releases.

## Metadata

**Confidence breakdown:**
- Runtime payload shapes & repo structure: HIGH — verified line-by-line from source files and running test suite (`9 tests in 1.785s`).
- FastAPI / Starlette / ASGI patterns: MEDIUM-HIGH — verified against official docs via web search; local `pip install` deferred to Phase 1 execution due to offline sandbox.

**Research date:** 2026-12-17
**Valid until:** 2027-01-17 (30 days for stable FastAPI/Pydantic v2 patterns)
