# Codebase Concerns

**Analysis Date:** 2026-12-17

## Tech Debt

**Coupling to Demo Seed Data & Startup Filesystem Writes:**
- Issue: Database initialization and demo resets unconditionally overwrite JSON/JSONL files in `data/` and seed hardcoded Indian enterprise demo customers (`CUST-101` through `CUST-301`), product docs, and workflows directly from Python constants. `KnowledgeRetriever`, `ResolutionConfidenceScorer`, and `HandoffService` import `PRODUCT_DOCS` and `RESOLUTION_WORKFLOWS` at module import time rather than reading from a database or versioned config store.
- Files: `db/database.py` (`seed_if_empty`, `reset_demo_data`), `data/seed_data.py` (`HISTORICAL_TICKETS`, `PRODUCT_DOCS`, `RESOLUTION_WORKFLOWS`, `SEED_CUSTOMERS`, `export_training_artifacts`), `ml/rag_engine.py`, `ml/confidence.py`, `services/handoff_service.py`
- Impact: Product policies, workflows, and customer profiles cannot be updated dynamically via API; startup requires write access to `data/` and `artifacts/`.
- Fix approach: Move product docs, workflows, and customer CRUD into database-backed repositories with migration scripts and explicit CLI seed commands instead of startup side effects.

**Monolithic UI + Unversioned REST API Coupling:**
- Issue: `app.py` serves both the Jinja2 HTML dashboard (`GET /` rendering `templates/index.html` with `SETTINGS` injected) and unversioned `/api/*` endpoints (`/api/chat`, `/api/customers`, `/api/handoffs`, etc.). API endpoints return inconsistent ad-hoc JSON shapes (`jsonify({"error": "..."})`) with no standard error envelope (`code`, `message`, `request_id`), no OpenAPI schema, no API versioning (`/api/v1`), and no CORS headers.
- Files: `app.py`, `templates/index.html`, `static/app.js`
- Impact: External SPA, mobile, or B2B webhook consumers cannot rely on a versioned contract, cross-origin browser access is blocked, and unhandled 500 errors return Flask HTML error pages instead of JSON.
- Fix approach: Separate API routes under `/api/v1` Blueprints, introduce `pydantic` request/response schemas and OpenAPI generation, register Flask global JSON error handlers with a uniform error envelope, and configure `Flask-CORS`.

**Hardcoded Demo Workflow Actions & Config Drift:**
- Issue: `WorkflowEngine.execute` hardcodes static demo outcomes (e.g., fixed `₹500.00` delay credit, `₹299.00` outage credit, static card `4821` / `9104`, static retry URL `https://pay.resolveai.in/upi-retry/...`, and hardcoded `₹` / `-₹` in `_fmt_inr`) instead of integrating external billing/courier/banking services or honoring `SETTINGS.currency_symbol` / `SETTINGS.currency_code`.
- Files: `services/workflow_engine.py`, `config.py`, `ml/language.py`
- Impact: Non-INR deployments or real downstream integrations require rewriting core workflow branches.
- Fix approach: Extract provider/action interfaces behind dependency-injected service clients and use `SETTINGS.currency_symbol` / `SETTINGS.currency_code` consistently.

**Disconnected PyTorch Artifact & Unused Dependencies:**
- Issue: `training/train_models.py` (`train_pytorch_intent_head`) trains and saves `artifacts/models/neural_intent_head.pt`, but `ml/intent_model.py` (`IntentClassifier`) only loads and runs `artifacts/models/intent_pipeline.joblib` (scikit-learn `TfidfVectorizer` + `LogisticRegression`). `requirements.txt` also declares `pydantic>=2.10.0`, `pandas>=2.2.0`, and `requests>=2.32.0`, none of which are imported in application code.
- Files: `training/train_models.py`, `ml/intent_model.py`, `requirements.txt`
- Impact: Misleading ML artifact inventory and bloated runtime dependency footprint (`torch`, `pandas`, `requests`).
- Fix approach: Either wire `neural_intent_head.pt` into inference or remove it and prune unused packages (or use `pydantic` for API DTO validation).

## Known Bugs

**Cross-Customer Conversation IDOR in `/api/chat`:**
- Symptoms: Passing a valid `customer_id` alongside a `conversation_id` belonging to a different customer appends the message to the other customer's conversation and returns their conversation/handoff payload.
- Files: `services/chatbot_orchestrator.py` (`handle_message`, lines 43-63), `app.py` (`chat`, lines 111-147)
- Trigger: `POST /api/chat` with `{"customer_id": "CUST-101", "conversation_id": "<CUST-301-conv-id>", "message": "..."}`.
- Workaround: None enforced server-side; `static/app.js` resets `activeConversationId` on customer dropdown change.

**Raw Unredacted PII Passed to Confidence Scorer & Workflow Engine:**
- Symptoms: `ChatbotOrchestrator.handle_message` runs `mask_pii(message_text)` to create `safe_text` for DB persistence and intent/sentiment, but passes raw `message_text` to `self.scorer.score(user_text=message_text, ...)` and `self.workflows.execute(..., user_text=message_text)`. Additionally, `mask_pii` is never applied to `HandoffService.send_agent_reply` messages or `SurveyFeedbackService.submit_survey` comments.
- Files: `services/chatbot_orchestrator.py` (lines 64-65, 164, 220), `services/handoff_service.py` (lines 117-124), `services/survey_feedback.py` (lines 32-38), `ml/pii_guard.py`
- Trigger: Any customer message containing Aadhaar/PAN/card/OTP sent into `handle_message`, or PII entered in agent replies/survey comments.
- Workaround: None.

**Wrong Record Selection & Non-Idempotent Workflow Mutations:**
- Symptoms: `WorkflowEngine._find_record` selects the first record matching `record_type` (ordered `record_id DESC` by `db/database.py:_hydrate_customer`), ignoring any specific order/record ID referenced in `user_text`. Repeated messages matching the same intent re-execute credits, refunds, or card freezes without idempotency checks.
- Files: `services/workflow_engine.py` (`_find_record`, lines 32-37; `execute`, lines 62-252), `db/database.py` (`_hydrate_customer`, line 244)
- Trigger: Customer with multiple orders (e.g., `CUST-101` asking about `ORD-0987`) or sending two consecutive delay/refund messages.
- Workaround: None.

**Duplicate CSAT Survey & Feedback Poisoning:**
- Symptoms: Multiple `POST /api/surveys` requests for the same `conversation_id` insert duplicate `surveys` and `feedback_records` rows (`surveys` has no `UNIQUE(conversation_id)` constraint). `IntentClassifier.train` duplicates each feedback sample 2x, allowing repeated submissions to skew `avg_csat` and overfit/poison intent classification.
- Files: `db/database.py` (`surveys` schema lines 136-145, `save_survey`), `services/survey_feedback.py` (`submit_survey`), `ml/intent_model.py` (`train`, lines 170-171)
- Trigger: Repeated `POST /api/surveys` calls with the same `conversation_id`.
- Workaround: UI hides `#surveyCard` after submission, but the API enforces no uniqueness.

**Hardcoded English Follow-Up on Escalated Threads & Substring Hint Collisions:**
- Symptoms: When a customer replies to an already `escalated` conversation, `ChatbotOrchestrator.handle_message` returns a hardcoded English message regardless of `detected_lang`. In `ml/language.py`, `inject_multilingual_english_hints` uses substring checks (`if foreign_kw in lowered`) without word boundaries, risking false keyword injections.
- Files: `services/chatbot_orchestrator.py` (lines 126-129), `ml/language.py` (`inject_multilingual_english_hints`, lines 270-276)
- Trigger: Follow-up message in Hindi/Bengali/Spanish/etc. on an escalated conversation; words containing substring keys from `MULTILINGUAL_TO_EN_HINTS`.
- Workaround: None.

**Handoff State Transition Overwrites:**
- Symptoms: `HandoffService.claim_handoff` and `send_agent_reply` do not validate prior handoff status; claiming or replying (`resolve_ticket=False`) to an already `resolved` handoff reverts its status back to `claimed`.
- Files: `services/handoff_service.py` (`claim_handoff`, lines 94-99; `send_agent_reply`, lines 101-160)
- Trigger: `POST /api/handoffs/<id>/claim` or `POST /api/handoffs/<id>/reply` on a resolved handoff.
- Workaround: None.

## Security Considerations

**Zero Authentication, Authorization, or Role Separation:**
- Risk: All endpoints in `app.py` are completely unauthenticated. Any anonymous caller can read all customer PII and transcripts (`GET /api/customers`, `GET /api/handoffs`, `GET /api/stream`), impersonate any customer (`POST /api/chat`), reply/resolve tickets as a human agent (`POST /api/handoffs/<id>/reply`), mutate global escalation thresholds (`POST /api/settings/threshold`), retrain the classifier (`POST /api/model/retrain`), or wipe the database (`POST /api/demo/reset`).
- Files: `app.py` (all routes, lines 33-256), `services/event_bus.py`
- Current mitigation: `SETTINGS.host` defaults to `127.0.0.1` (`config.py:21`).
- Recommendations: Implement API key / JWT bearer authentication and RBAC scopes separating customer, agent, and admin/ops endpoints; scope SSE streams and conversation lookups by authenticated principal/tenant.

**No Request Validation, Payload Limits, or Rate Limiting:**
- Risk: `app.py` has no `MAX_CONTENT_LENGTH`, no `pydantic` schema validation (bounds on `message` length, `csat_score`, enum values, or types), and no rate limiting. Unbounded calls to `/api/model/retrain` (CPU-intensive CV + fit) or `/api/chat` (fuzzy matching + external Gemini API calls) enable DoS and external LLM cost abuse.
- Files: `app.py`, `ml/intent_model.py`, `ml/llm_adapter.py`
- Current mitigation: Only `confidence_threshold` (`0.30..0.95` in `app.py:52`) and `csat_score` (`1..5` in `services/survey_feedback.py:31`) are clamped.
- Recommendations: Add `MAX_CONTENT_LENGTH`, `pydantic` request validation returning HTTP 400/422, and rate limiting (e.g., `Flask-Limiter`) per client/API key.

**DOM XSS Attribute Injection Vector & Silent External LLM Failures:**
- Risk: `static/app.js` constructs inline `onclick="openConversation('${escapeHtml(id)}')"` and `onclick="selectHandoff('${escapeHtml(id)}')"` strings where `escapeHtml` does not escape single/double quotes (`'`/`"`). On the backend, `ml/llm_adapter.py` catches bare `Exception` silently (lines 22-23, 76-77) without logging or timeouts, hiding invalid `GEMINI_API_KEY` or API errors behind fallback responses.
- Files: `static/app.js` (`escapeHtml` lines 22-27; inline `onclick` lines 182, 222, 574, 706), `ml/llm_adapter.py` (lines 17-23, 60-78)
- Current mitigation: HTML `<`/`>`/`&` characters are escaped in `static/app.js`.
- Recommendations: Replace inline `onclick` attributes with `data-*` event delegation in `static/app.js`; add structured error logging and explicit request timeouts in `ml/llm_adapter.py`.

## Performance Bottlenecks

**SQLite Connection-Per-Query & Missing Pragmas/Indexes:**
- Problem: Every `SupportDatabase` method opens and closes a new `sqlite3.connect(..., check_same_thread=False)` connection without `PRAGMA journal_mode=WAL` or `busy_timeout`, and `ChatbotOrchestrator.handle_message` executes 5+ separate connections/transactions per `/api/chat` call. No secondary indexes exist on foreign keys (`customer_id`, `conversation_id`, `status`).
- Files: `db/database.py` (`connect` lines 30-39, `_init_schema` lines 41-158)
- Cause: Single-file SQLite default rollback journal locks the entire DB on writes.
- Improvement path: Enable `WAL` mode and `busy_timeout`, add indexes on lookup columns, consolidate multi-step operations into single transactions, and migrate to PostgreSQL + connection pooling for multi-worker API deployment.

**N+1 Queries & Unbounded List Endpoints:**
- Problem: `SupportDatabase.list_customers` runs `SELECT * FROM customer_records` once per customer (`_hydrate_customer`), and `ProactiveOutreachEngine.scan_and_notify` queries `list_proactive_alerts(customer_id)` inside the inner record loop. `GET /api/customers`, `GET /api/handoffs`, `GET /api/proactive/alerts`, and `GET /api/analytics` return full unpaginated result sets.
- Files: `db/database.py` (`list_customers` lines 228-231, `list_handoffs`, `list_proactive_alerts`, `list_feedback_records`), `services/proactive_outreach.py` (lines 54-60), `app.py` (lines 77-79, 148-151, 201-204, 241-250)
- Cause: Demo-scale queries without pagination or batch joins.
- Improvement path: Add `limit`/`offset` pagination to all list endpoints, use batch queries/joins, and remove raw `feedback_records` dumps from `GET /api/analytics`.

**Synchronous Retraining & Per-Token Fuzzy Matching:**
- Problem: `POST /api/model/retrain` blocks the Flask request thread while running TF-IDF fitting, LogisticRegression training, 4-fold `StratifiedKFold` cross-validation, and `joblib.dump`. Every inference request runs `difflib.get_close_matches` per unknown token in `normalize_noisy_text`.
- Files: `app.py` (lines 252-255), `ml/intent_model.py` (`normalize_noisy_text` lines 93-107, `train` lines 158-204)
- Cause: Synchronous execution on the web worker thread.
- Improvement path: Offload retraining to an async background worker/job queue and cache normalized tokens or replace per-token `difflib` scans with precomputed vocabulary/symspell lookup.

## Fragile Areas

**Non-Atomic Multi-Step State Transitions:**
- Files: `services/chatbot_orchestrator.py` (`handle_message`), `services/proactive_outreach.py` (`scan_and_notify`), `services/handoff_service.py` (`send_agent_reply`)
- Why fragile: Each flow performs sequential DB reads and writes across independent `with self.connect()` blocks. Exceptions mid-request (e.g., during LLM API call or record update) persist partial conversations/messages without corresponding bot replies, handoffs, or proactive alerts.
- Safe modification: Wrap multi-step mutations in an explicit unit-of-work DB transaction or persist external side effects via idempotent outbox jobs.
- Test coverage: Failure/rollback mid-orchestration is untested.

**Hardcoded Intent Name Synchronization Across Four Modules:**
- Files: `data/seed_data.py`, `services/workflow_engine.py`, `services/chatbot_orchestrator.py` (lines 77-82), `ml/confidence.py` (line 60)
- Why fragile: Adding, renaming, or removing an intent requires manually updating `HISTORICAL_TICKETS`, `PRODUCT_DOCS`, `RESOLUTION_WORKFLOWS`, `WorkflowEngine.execute` `if/elif` branches, and `proactive_*` hints with no startup validation.
- Safe modification: Centralize intent enums/registry and add startup consistency assertions and tests.
- Test coverage: Only 3–4 intents are exercised end-to-end in `tests/test_chatbot.py`.

**`ValueError` Overloading in HTTP Error Mapping:**
- Files: `app.py` (`chat` lines 145-146, `submit_survey` lines 238-239)
- Why fragile: Catching `ValueError` and returning HTTP `404` conflates missing entities with malformed input or domain validation errors.
- Safe modification: Introduce distinct domain exceptions (`EntityNotFoundError` -> 404, `ValidationError` -> 400/422, `OwnershipError` -> 403).
- Test coverage: 400/404/403 API error paths in `app.py` are untested.

## Scaling Limits

**Single-Process In-Memory State (`EventBus`, Threshold, Model Pipeline):**
- Current capacity: 1 Python process (`app.py` runs Flask dev server `application.run(...)`); `EventBus` holds up to 100 queued events per subscriber (`services/event_bus.py:19`) in an in-memory `set` (`_subscribers`), and each `/api/stream` client blocks a server thread indefinitely.
- Limit: Fails immediately above 1 worker process or replica: SSE events published on worker A are invisible to subscribers on worker B; `POST /api/settings/threshold` only updates `orchestrator.scorer.threshold` in one process and resets on restart; `POST /api/model/retrain` swaps `self.pipeline` without a lock and leaves other workers on stale models.
- Scaling path: Replace `EventBus` with Redis Pub/Sub or a message broker, persist runtime settings (threshold) in DB/Redis, use WSGI/ASGI workers (e.g., Gunicorn with gevent/uvicorn) behind a reverse proxy, and distribute model artifacts via versioned object storage/model registry with thread-safe hot reload.

## Dependencies at Risk

**Unpinned `requirements.txt` & Heavy Runtime Footprint:**
- Risk: All 9 dependencies in `requirements.txt` use `>=` minimum bounds only (`Flask>=3.1.0`, `scikit-learn>=1.6.0`, `torch>=2.5.0`, `google-genai>=1.0.0`, etc.) with no lockfile, and `artifacts/models/intent_pipeline.joblib` uses pickle-based `joblib` serialization coupled to the installed `scikit-learn` version.
- Impact: Rebuilding environments can silently break `joblib.load` deserialization or change `google-genai` SDK behavior; `torch` + `pandas` + `requests` bloat deployment images.
- Migration plan: Pin exact versions via `pip-compile`/`uv.lock`, separate `training/requirements-train.txt` (`torch`, `pandas`), and verify model compatibility on startup.

## Missing Critical Features

**Production API Foundations:**
- Problem: No authentication/RBAC, no `pydantic` request/response schema validation or OpenAPI spec, no `/api/v1` versioning, no standardized JSON error envelope, no CORS configuration, no rate limiting, and no structured request logging or correlation IDs.
- Blocks: Exposing the service as a multi-tenant or external REST API platform.

**Customer, Record, & Knowledge Base CRUD APIs:**
- Problem: Only `GET /api/customers` and `POST /api/demo/reset` exist; there are no endpoints to onboard customers, update order/billing/telecom records, or manage `PRODUCT_DOCS`/`RESOLUTION_WORKFLOWS` dynamically.
- Blocks: Integration with real CRM, OMS, billing, or CMS systems.

**Async Job Processing & Outbound Notification Channels:**
- Problem: Proactive outreach (`POST /api/proactive/scan`) and model retraining (`POST /api/model/retrain`) require manual synchronous HTTP calls; proactive alerts only write to SQLite and SSE rather than dispatching email, SMS, WhatsApp, or webhooks.
- Blocks: Automated operational monitoring and headless API-driven customer notifications.

## Test Coverage Gaps

**API Error Paths, Validation, & Cross-Customer Isolation:**
- What's not tested: Invalid JSON/missing fields (400), nonexistent `customer_id`/`conversation_id`/`handoff_id` (404), threshold validation errors, cross-customer `conversation_id` reuse in `POST /api/chat`, `/api/stream` SSE HTTP response, and `HandoffService` invalid state transitions (e.g., replying to a resolved ticket).
- Files: `app.py`, `services/chatbot_orchestrator.py`, `services/handoff_service.py`, `tests/test_chatbot.py`
- Risk: Regressions in API status codes, data isolation, and ticket lifecycle go undetected.
- Priority: High

**External LLM Adapter, RAG Ranking, & Training Pipeline:**
- What's not tested: `ml/llm_adapter.py` (`USE_EXTERNAL_LLM=true`, Gemini SDK errors/fallback), `ml/rag_engine.py` (`KnowledgeRetriever` ranking/industry boost), `services/chatbot_orchestrator.py` already-escalated follow-up path (lines 111-152), `services/workflow_engine.py` `resolved=False` fallback (lines 253-258), and `training/train_models.py` (`export_sft_dataset`, `train_pytorch_intent_head`).
- Files: `ml/llm_adapter.py`, `ml/rag_engine.py`, `services/chatbot_orchestrator.py`, `services/workflow_engine.py`, `training/train_models.py`
- Risk: External LLM integration failures or RAG/training regressions are invisible in CI.
- Priority: Medium

**Concurrency, Thread-Safety, & EventBus Overflow:**
- What's not tested: Concurrent `/api/chat` writes against SQLite (`database is locked`), concurrent `IntentClassifier.predict` vs `train`, and `EventBus` queue-full drop behavior (`maxsize=100`).
- Files: `db/database.py`, `ml/intent_model.py`, `services/event_bus.py`
- Risk: Production load causes silent lock errors or race conditions.
- Priority: High

---

*Concerns audit: 2026-12-17*
