<!-- refreshed: 2026-12-17 -->
# Architecture

**Analysis Date:** 2026-12-17

## System Overview

```text
┌─────────────────────────────────────────────────────────────────────────┐
│             Browser UI (`templates/index.html`, `static/app.js`)        │
│  4-Tab Single-Page Shell: Chat | Live Handoff | Proactive | Analytics   │
└───────────────┬─────────────────────────────────────────▲───────────────┘
                │ JSON REST (`/api/*`)                    │ SSE (`/api/stream`)
                ▼                                         │
┌─────────────────────────────────────────────────────────┴───────────────┐
│                Flask App & API Layer (`app.py`: `create_app`)           │
│  Routes + `EventBus` (`services/event_bus.py`)                          │
└───┬─────────────────┬──────────────────┬──────────────────┬─────────────┘
    │                 │                  │                  │
    ▼                 ▼                  ▼                  ▼
┌───────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐
│Orchestrator│ │HandoffService│  │ProactiveEng. │  │SurveyFeedbackService │
│`services/  │ │`services/    │  │`services/    │  │`services/            │
│chatbot_    │ │handoff_      │  │proactive_    │  │survey_feedback.py`   │
│orchestrator│ │service.py`   │  │outreach.py`  │  │                      │
│.py`        │ └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘
└─────┬─────┘         │                 │                     │
      │               │                 │                     │
      ▼               │                 │                     │
┌───────────────────────────────────────────────────────┐     │
│ ML & Guardrail Pipeline (`ml/`)                       │     │
│ `pii_guard.py` -> `language.py` -> `intent_model.py`  │     │
│ `sentiment.py` -> `rag_engine.py` -> `confidence.py`  │     │
│ -> `llm_adapter.py`                                   │     │
└─────┬─────────────────────────────────────────────────┘     │
      │                                                       │
      ▼                                                       ▼
┌───────────────────────────┐   ┌─────────────────────────────────────────┐
│ `WorkflowEngine`          │   │ `SupportDatabase` (`db/database.py`)    │
│ (`services/               │◄─►│ SQLite (`artifacts/support_chatbot.db`) │
│ workflow_engine.py`)      │   │ + Seed Data (`data/seed_data.py`)       │
└───────────────────────────┘   └─────────────────────────────────────────┘
```

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| Web Entrypoint & REST/SSE API | Wires services, serves UI shell, exposes `/api/*` endpoints, publishes SSE events | `app.py` |
| Runtime Configuration | Loads env settings (`HOST`, `PORT`, `CONFIDENCE_THRESHOLD`, Gemini flags, INR defaults, industry profiles) | `config.py` |
| Central Orchestrator | Runs end-to-end message pipeline from PII masking to workflow execution or escalation | `services/chatbot_orchestrator.py` |
| Autonomous Workflow Engine | Executes stateful domain actions and formats INR (`₹`) multilingual summaries | `services/workflow_engine.py` |
| Handoff Service | Packages zero-repeat escalation packets and handles specialist claim/reply/resolve | `services/handoff_service.py` |
| Proactive Outreach Engine | Scans customer records for anomalies and creates proactive conversations/alerts | `services/proactive_outreach.py` |
| Survey & Retraining Service | Persists CSAT surveys, extracts training samples, retrains `IntentClassifier` | `services/survey_feedback.py` |
| Real-Time Event Bus | Thread-safe in-memory pub/sub queue streaming SSE frames to connected browsers | `services/event_bus.py` |
| ML & NLP Modules | PII redaction, language detection, noisy-text intent classification, sentiment, RAG, confidence scoring, NLG/LLM | `ml/*.py` |
| SQLite Repository | Schema creation, seeding, CRUD for customers, records, conversations, messages, handoffs, alerts, surveys, feedback | `db/database.py` |
| Offline Training Pipeline | Trains sklearn + PyTorch intent models and exports SFT JSONL | `training/train_models.py` |
| UI Shell & Client Controller | Jinja2 single-page HTML shell, vanilla JS state/API/SSE client, CSS design tokens | `templates/index.html`, `static/app.js`, `static/styles.css` |

## Pattern Overview

**Overall:** Modular Layered Monolith (Flask Factory + Service Layer + ML Pipeline + SQLite Repository) coupled to a Single-Page Vanilla JS Frontend via REST + Server-Sent Events (SSE).

**Key Characteristics:**
- **Factory-scoped service composition:** `create_app()` in `app.py:18-31` instantiates `SupportDatabase`, `IntentClassifier`, `ChatbotOrchestrator`, `ProactiveOutreachEngine`, `HandoffService`, `SurveyFeedbackService`, and `EventBus` once per app instance and binds them to route closures.
- **Confidence-gated autonomy:** `ResolutionConfidenceScorer` (`ml/confidence.py:32-140`) decides per turn whether to execute an autonomous SQLite-backed workflow (`WorkflowEngine`) or escalate with full context (`HandoffService`).
- **Dual-channel UI updates:** User mutations return synchronous JSON from `/api/*`, while `EventBus` broadcasts `chat_message`, `handoff_updated`, `proactive_alert`, and `threshold_updated` over `/api/stream` so other open tabs/views synchronize automatically.

## Layers

**Presentation Layer (Templates & Static Assets):**
- Purpose: Renders the 4-tab dashboard (`Customer Chat`, `Live Agent Handoff`, `Proactive Outreach`, `Analytics & Model Lab`) and drives all user interactions in the browser.
- Location: `templates/index.html`, `static/app.js`, `static/styles.css`
- Depends on: Flask `GET /` template injection (`settings`) and `/api/*` + `/api/stream` endpoints in `app.py`.

**Web API & Real-Time Transport Layer:**
- Purpose: Validates HTTP JSON payloads, delegates to domain services, triggers `EventBus.publish(...)`, and streams SSE responses.
- Location: `app.py`
- Depends on: `config.SETTINGS`, `db.database.SupportDatabase`, `ml.intent_model.IntentClassifier`, `ml.sentiment.summarize_sentiment_trajectory`, and `services/*`.

**Domain Services Layer:**
- Purpose: Encapsulates business workflows: message orchestration, autonomous order/telecom/banking remediation, live agent handoffs, proactive anomaly scans, CSAT collection, and SSE delivery.
- Location: `services/` (`chatbot_orchestrator.py`, `workflow_engine.py`, `handoff_service.py`, `proactive_outreach.py`, `survey_feedback.py`, `event_bus.py`)
- Depends on: `ml/*`, `db/database.py`, `data/seed_data.py`, `config.py`.

**ML & Guardrail Pipeline Layer:**
- Purpose: Provides local NLP inference, PII redaction, multilingual templates, lexicon sentiment tracking, TF-IDF RAG retrieval, explainable escalation scoring, and optional Gemini polishing.
- Location: `ml/` (`pii_guard.py`, `language.py`, `intent_model.py`, `sentiment.py`, `rag_engine.py`, `confidence.py`, `llm_adapter.py`)
- Depends on: `config.py`, `data/seed_data.py`, `artifacts/models/intent_pipeline.joblib`.

**Persistence & Seed Data Layer:**
- Purpose: Manages SQLite schema/transactions and exports seed datasets (`historical_tickets.jsonl`, `product_docs.json`, `resolution_workflows.json`).
- Location: `db/database.py`, `data/seed_data.py`, `data/*`, `artifacts/support_chatbot.db`

## Data Flow

### Primary Request / Message Lifecycle (`POST /api/chat`)

1. **HTTP ingress (`app.py:111-146`):** `chat()` validates `customer_id` and `message` (optional `conversation_id`), calls `orchestrator.handle_message(...)`, publishes `chat_message` (and `handoff_updated` if a handoff was created) to `event_bus`, and returns the JSON payload.
2. **Customer & language resolution (`services/chatbot_orchestrator.py:43-62`):** Loads `customer` from `SupportDatabase` (raises `ValueError` -> HTTP 404 if missing). Calls `detect_language()` (`ml/language.py:230`) using conversation language or `customer["preferred_language"]` as fallback; preserves prior non-English language on short (`<= 2` words) low-confidence replies. Creates a `conversations` row if `conversation_id` is absent.
3. **PII guardrail (`services/chatbot_orchestrator.py:64-65`, `ml/pii_guard.py:33-62`):** `mask_pii(message_text)` redacts 16-digit card numbers (preserving last 4), 12-digit Aadhaar numbers, PANs, OTPs, and CVV/PIN/MPINs into `safe_text` while keeping `₹` currency values intact.
4. **Proactive thread context enrichment (`services/chatbot_orchestrator.py:68-82`):** If `conv["is_proactive"]` is true and `safe_text` has `<= 4` words (e.g., `"retry"`), appends domain keywords based on the latest `proactive_*` bot message intent before classification.
5. **Sentiment & Intent (`services/chatbot_orchestrator.py:84-108`):**
   - `analyze_sentiment(safe_text)` (`ml/sentiment.py:127-194`) computes `sentiment_score` (`-1.0..1.0`), `anger_score`, `urgency_score`, `label`, and `recommended_tone` using multilingual lexicons, CAPS ratio, and `!` count.
   - `IntentClassifier.predict(classification_text)` (`ml/intent_model.py:206-222`) runs `normalize_noisy_text()` (injecting multilingual hints from `ml/language.py`, expanding `SLANG_TYPO_MAP`, and `difflib` fuzzy-matching `DOMAIN_VOCAB`) followed by a `FeatureUnion` (`word_tfidf` 1-2 ngrams + `char_wb` 3-5 ngrams) + `LogisticRegression`.
   - Saves the PII-masked customer message (`db.add_message`), then recomputes `summarize_sentiment_trajectory(messages)`.
6. **Already-escalated short-circuit (`services/chatbot_orchestrator.py:111-152`):** If `updated_conv["status"] == "escalated"`, updates the active handoff's `transcript_json`, appends a reassuring bot acknowledgement, and returns immediately without re-running workflows.
7. **RAG retrieval & Confidence scoring (`services/chatbot_orchestrator.py:155-178`):**
   - `KnowledgeRetriever.retrieve()` (`ml/rag_engine.py:26-61`) ranks `PRODUCT_DOCS` via TF-IDF cosine similarity plus `+0.35` intent-match boost and `+0.08` industry-match boost.
   - `ResolutionConfidenceScorer.score()` (`ml/confidence.py:38-140`) combines weighted `intent_certainty` (0.46), `rag_similarity` (0.24), `context_grounding` (0.20), and `autonomous_eligible` (0.10), minus penalties for non-autonomous/critical workflows (`fraud_unauthorized_wire`, `legal_executive_escalation`), explicit human/legal keywords, `>= ₹50,000` / `lakh` / `crore` amounts, sustained anger, or low raw probability (`< 0.22`), comparing `final_score < self.threshold`.
8. **Branch A — Escalate (`services/chatbot_orchestrator.py:184-214`):** `ResponseAdapter.polish_response(..., should_escalate=True)` builds a localized escalation notice; `HandoffService.escalate_conversation()` (`services/handoff_service.py:20-92`) creates (or reuses existing `pending`/`claimed`) a `handoffs` packet containing customer profile, transcript, confidence breakdown, sentiment summary, SOP-based `suggested_resolution`, and `draft_agent_reply`, and sets conversation status to `escalated`.
9. **Branch B — Autonomous Workflow (`services/chatbot_orchestrator.py:215-261`):**
   - `WorkflowEngine.execute()` (`services/workflow_engine.py:46-258`) mutates `customer_records` in SQLite (e.g., `DELAY_COMPENSATED` ₹500 credit, `REFUND_INITIATED` + pickup label, `RETRY_LINK_SENT` 48h hold, `NETWORK_REFRESH_SENT` ₹299 credit, `BILL_ADJUSTED` IR pack, `ESIM_PROVISIONED`, `PROVISIONAL_CREDIT_ISSUED`, `CARD_FROZEN_REPLACED`, or claim lookup) and returns localized `summary`.
   - `ResponseAdapter.polish_response()` (`ml/llm_adapter.py:31-79`) prepends a localized empathy/greeting opener and appends the policy citation (`doc_id: title`), optionally rewriting via `google.genai` (`SETTINGS.fine_tuned_model_id`) if `USE_EXTERNAL_LLM=true` and `GEMINI_API_KEY` is set.
   - If `workflow_result["resolved"]` is true, updates conversation status to `resolved_auto`, appends a localized `survey_prompt` bot message (`metadata={"trigger_survey": True}`), and returns `trigger_survey: True`.

### Secondary Flows

**Live Agent Handoff (`services/handoff_service.py`, `app.py:148-199`):**
1. Agent views `GET /api/handoffs` in the Handoff Workbench (`static/app.js:559-637`).
2. `POST /api/handoffs/<handoff_id>/claim` marks the handoff `claimed`, sets `assigned_agent`, and publishes `handoff_updated`.
3. `POST /api/handoffs/<handoff_id>/reply` appends a `human_agent` message; if `resolve_ticket=true`, also appends a localized `survey_prompt` bot message and sets conversation status to `agent_resolved` and handoff status to `resolved`. Publishes both `chat_message` and `handoff_updated` over SSE.

**Proactive Outreach (`services/proactive_outreach.py`, `app.py:201-213`):**
1. `POST /api/proactive/scan` calls `ProactiveOutreachEngine.scan_and_notify()`, inspecting `customer_records` for `DELAYED_IN_TRANSIT`, `PAYMENT_FAILED`, or `TOWER_DEGRADATION`.
2. Deduplicates against `proactive_alerts` by `(customer_id, record_id, issue_type)`, creates a conversation with `is_proactive=True`, inserts a localized `proactive_*` bot message, persists a `proactive_alerts` row, and publishes `proactive_alert` over SSE.

**Closed-Loop CSAT & Model Retraining (`services/survey_feedback.py`, `training/train_models.py`, `app.py:215-255`):**
1. `POST /api/surveys` stores a `surveys` row; if `csat_score >= 4 and resolved_confirmed` or `corrected_intent` is provided, logs the customer's first message to `feedback_records`.
2. `POST /api/model/retrain` loads all `feedback_records`, calls `IntentClassifier.train(extra_feedback=...)` (weighting each feedback sample 2x alongside `HISTORICAL_TICKETS`), overwrites `artifacts/models/intent_pipeline.joblib`, and marks pending records `used_in_training = 1`.
3. Offline `training/train_models.py` additionally exports `artifacts/sft_finetuning_dataset.jsonl` and trains a PyTorch MLP (`artifacts/models/neural_intent_head.pt`) over char n-gram TF-IDF features.

**Real-Time SSE Transport (`services/event_bus.py`, `app.py:37-43`, `static/app.js:881-919`):**
1. Browser opens `new EventSource("/api/stream")`; `EventBus.stream()` registers a `queue.Queue(maxsize=100)` and emits `event: connected` plus `: keepalive` comments every 15s.
2. Mutating routes call `event_bus.publish(event_type, payload)` (`chat_message`, `handoff_updated`, `proactive_alert`, `threshold_updated`, `demo_reset`), dropping oldest items if a subscriber queue is full.

### Flask API Routes vs. HTML UI Coupling

The frontend and backend are **tightly coupled as a same-origin monolith** rather than decoupled microservices:
- **Server-injected boot config:** `GET /` (`app.py:33-35`) renders `templates/index.html` with Jinja2 `{{ settings.app_name }}` and `{{ settings.confidence_threshold }}` directly into the header, slider input, and threshold gauge marker (`templates/index.html:6, 29, 45, 47, 176, 181`).
- **Monolithic 4-tab DOM + Vanilla JS controller:** All four views (`#tab-chat`, `#tab-handoff`, `#tab-proactive`, `#tab-analytics`) reside in `templates/index.html` and are driven by `static/app.js` using direct `document.getElementById(...)` bindings, relative `/api/*` `fetch()` calls, and inline `onclick` handlers (`openConversation`, `selectHandoff`) attached to `window`.
- **Hardcoded demo seed coupling:** `templates/index.html:196-203` hardcodes 8 quick-scenario `.chip` buttons referencing `data-customer` IDs (`CUST-101`, `CUST-102`, `CUST-103`, `CUST-201`, `CUST-301`) defined in `data/seed_data.py:293-456`.
- **Split sync paths:**
  - `POST /api/chat` returns full turn telemetry (`intent`, `sentiment`, `confidence`, `rag_docs`, `workflow_result`, `pii_redactions`), after which `static/app.js:389-391` immediately re-fetches `GET /api/conversations/<id>` and `GET /api/customers/<id>`, plus `GET /api/analytics` for tab badges.
  - `static/app.js` listens via SSE to `chat_message`, `handoff_updated`, `proactive_alert`, and `threshold_updated`, triggering targeted REST re-fetches (`GET /api/conversations/<id>`, `GET /api/handoffs`, `GET /api/proactive/alerts`, `GET /api/analytics`).
  - `POST /api/demo/reset` publishes `demo_reset` on `EventBus` (`app.py:60`), which `static/app.js` does not subscribe to—only the initiating browser tab refreshes all views in its `click` handler (`static/app.js:861-870`).
  - `GET /api/health` (`app.py:63-75`) is exposed for diagnostics and not consumed by `static/app.js`.

| Flask Route (`app.py`) | UI Consumer (`templates/index.html` / `static/app.js`) | SSE Event Emitted |
|------------------------|---------------------------------------------------------|-------------------|
| `GET /` | Entry HTML shell (`templates/index.html`) | — |
| `GET /api/stream` | `connectSSE()` (`static/app.js:881`) | `connected`, `: keepalive` |
| `GET /api/health` | Not called by UI | — |
| `GET /api/customers`, `GET /api/customers/<id>` | Sidebar selector, profile, records, conv list, proactive banner (`static/app.js:89-187`) | — |
| `GET /api/conversations/<id>` | `openConversation()`, post-send refresh, SSE `chat_message` (`static/app.js:265, 389, 891`) | — |
| `POST /api/chat` | `#chatForm` submit & `.chip` click (`static/app.js:379, 503, 513`) | `chat_message`, `handoff_updated` |
| `GET /api/handoffs` | `loadHandoffs()` on tab switch / refresh / SSE (`static/app.js:559`) | — |
| `POST /api/handoffs/<id>/claim` | `#claimHandoffBtn` (`static/app.js:641`) | `handoff_updated` |
| `POST /api/handoffs/<id>/reply` | `#sendAgentReplyBtn`, `#resolveAgentTicketBtn` (`static/app.js:653`) | `chat_message`, `handoff_updated` |
| `GET /api/proactive/alerts` | `loadProactiveAlerts()` (`static/app.js:686`) | — |
| `POST /api/proactive/scan` | `#scanProactiveBtn` (`static/app.js:713`) | `proactive_alert` |
| `POST /api/surveys` | `#submitSurveyBtn` (`static/app.js:536`) | — |
| `GET /api/analytics` | `loadAnalytics()`, `refreshBadges()` (`static/app.js:723, 819`) | — |
| `POST /api/model/retrain` | `#retrainModelBtn` (`static/app.js:812`) | — |
| `POST /api/settings/threshold` | `#thresholdSlider` change (`static/app.js:852`) | `threshold_updated` |
| `POST /api/demo/reset` | `#resetDemoBtn` (`static/app.js:861`) | `demo_reset` |

## Key Abstractions

**`ChatbotOrchestrator` (`services/chatbot_orchestrator.py`):**
- Purpose: Single coordinator for `handle_message()`, maintaining the invariant that every customer turn passes through PII redaction, language detection, sentiment, intent prediction, confidence scoring, and DB persistence before branching to autonomous workflow or handoff.

**`SupportDatabase` (`db/database.py`):**
- Purpose: Encapsulates all SQLite connections, schema initialization, JSON serialization of nested fields (`metadata_json`, `transcript_json`, `confidence_breakdown_json`), and demo seeding/reset.

**`ResponseAdapter` (`ml/llm_adapter.py`):**
- Purpose: Abstracts response generation behind `polish_response()`, switching transparently between `local_finetuned_nlg_v1` and `fine_tuned_llm:<fine_tuned_model_id>` via `google-genai`.

## Entry Points

- **Web Server (`app.py:260-262`):** `python app.py` runs `create_app().run(host=SETTINGS.host, port=SETTINGS.port, debug=SETTINGS.debug)` (default `127.0.0.1:5050`).
- **Model Training (`training/train_models.py:104-116`):** `python training/train_models.py` trains `IntentClassifier`, exports `artifacts/sft_finetuning_dataset.jsonl`, and trains `artifacts/models/neural_intent_head.pt`.
- **Seed Artifact Export (`data/seed_data.py:473-475`):** `python data/seed_data.py` writes `data/*.json` and `data/*.jsonl`.
- **Test Suite (`tests/test_chatbot.py`):** `python -m unittest discover -s tests -v` spins up isolated `create_app(db_path=..., confidence_threshold=0.65)` instances via Flask's `test_client()`.

## Architectural Constraints

- **In-memory single-process state:** `EventBus._subscribers` (`services/event_bus.py:16`) and `orchestrator.scorer.threshold` (`app.py:53`) reside in Python process memory. Multi-worker WSGI servers (e.g., Gunicorn with >1 worker) would split SSE subscriber sets and threshold mutations across processes.
- **Transient threshold setting:** Live updates to `/api/settings/threshold` mutate `orchestrator.scorer.threshold` in memory only and revert to `SETTINGS.confidence_threshold` on restart.
- **Module-level startup side effects:** Importing `config.py` creates `models/`, `data/`, and `artifacts/` directories (`config.py:62-64`). Instantiating `SupportDatabase` calls `export_training_artifacts()`, rewriting `data/` JSON/JSONL files from `data/seed_data.py` (`db/database.py:161, 211`).
- **Dual intent model artifact:** `training/train_models.py` produces both `artifacts/models/intent_pipeline.joblib` and `artifacts/models/neural_intent_head.pt`, but runtime `IntentClassifier` (`ml/intent_model.py`) loads and serves only `intent_pipeline.joblib`.
- **Raw vs. masked text boundary (`services/chatbot_orchestrator.py:64-65, 163-170, 216-221`):** `mask_pii()` redacts text stored in SQLite, sent to sentiment/intent/RAG, and passed to `ResponseAdapter`, whereas `ResolutionConfidenceScorer.score()` and `WorkflowEngine.execute()` receive the original `message_text`.
- **Escalated follow-up localization gap (`services/chatbot_orchestrator.py:126-129`):** When a conversation is already `escalated`, the bot's acknowledgement message is hardcoded in English instead of calling `localize()`.

## Error Handling

**Strategy:** Boundary exception translation in `app.py` with defensive fallbacks in ML adapters.

**Patterns:**
- `app.py` catches `ValueError` from `orchestrator.handle_message` and `survey_service.submit_survey` to return HTTP `404` JSON errors, and returns `400` on missing/non-numeric fields (`app.py:50-51, 118-119, 145-146, 174-175, 219-224, 238-239`).
- `ResponseAdapter` (`ml/llm_adapter.py:18-23, 60-77`) silently catches external Gemini client initialization or generation failures and falls back to the deterministic localized draft.
- `static/app.js:12-20, 432-435, 553-555` checks `res.ok`, throws `data.error`, removes pending typing indicators on chat failure, and surfaces errors via `showToast(..., "error")`.

## Cross-Cutting Concerns

- **PII Protection:** Enforced at orchestrator ingress via `ml/pii_guard.py` before DB persistence, sentiment, intent classification, and external LLM calls.
- **Multilingual Localization:** Handled across `ml/language.py` (detection, cross-lingual hints, lifecycle templates), `ml/sentiment.py` (multilingual negative/positive tokens), and `services/workflow_engine.py` (`_msg()` per-intent translations across `en`, `es`, `fr`, `de`, `hi`, `bn`, `pt`).
- **Real-Time State Sync:** Handled via `services/event_bus.py` SSE stream + client-side `EventSource` listeners in `static/app.js:881-919`.

---

*Architecture analysis: 2026-12-17*
