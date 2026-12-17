# ResolveAI — API-First Enterprise Customer Support Platform

## Vision

Transform **ResolveAI** from a monolithic Flask + Jinja2 demo application into a production-ready, **headless API-based platform** powered by **FastAPI**, versioned under `/api/v1`, with native Pydantic schemas, interactive OpenAPI/Swagger documentation, API key + role-based scope security, and database-backed customer/record/knowledge management. The existing web dashboard (`templates/index.html`, `static/app.js`) is preserved strictly as an optional consumer client pointing to `/api/v1`.

## Existing System Context (Brownfield Baseline)

- **Core ML & Domain Engine (Keep & Reuse):**
  - `ml/intent_model.py` (`IntentClassifier`: TF-IDF word + `char_wb` n-gram + `LogisticRegression` pipeline with Hinglish/Banglish/SMS typo normalization)
  - `ml/rag_engine.py` (`KnowledgeRetriever`: TF-IDF cosine similarity + metadata boosting)
  - `ml/pii_guard.py` (`mask_pii` for Aadhaar, PAN, 16-digit card numbers, OTPs, CVV/MPIN while preserving INR `₹` amounts)
  - `ml/language.py` (7-language detection & localization: `en`, `hi`, `bn`, `es`, `fr`, `de`, `pt`)
  - `ml/sentiment.py` (turn-by-turn sentiment, anger, urgency, trajectory)
  - `ml/confidence.py` (multi-signal confidence & high-value/legal escalation scorer)
  - `ml/llm_adapter.py` (optional `google-genai` Gemini NLG refinement with local fallback)
  - `services/` (`ChatbotOrchestrator`, `WorkflowEngine`, `HandoffService`, `ProactiveOutreachEngine`, `SurveyFeedbackService`, `EventBus`)
  - `db/database.py` (`SupportDatabase` on SQLite)
- **Current Limitations Identified in `.planning/codebase/CONCERNS.md`:**
  - Monolithic Flask app serving Jinja2 UI on `/` and unversioned `/api/*` endpoints with ad-hoc JSON responses.
  - Zero authentication, authorization, RBAC, rate limiting, or CORS.
  - Cross-customer conversation IDOR in `/api/chat`, unredacted PII passed to confidence/workflow engines and agent replies, duplicate CSAT survey poisoning, non-idempotent workflow mutations, and non-atomic multi-step DB writes.
  - Hardcoded seed data (`data/seed_data.py`) imported at module load time instead of dynamic CRUD APIs; runtime threshold and `EventBus` held only in process memory.

## Architectural Decisions (Locked for Milestone 1)

| Decision | Choice | Rationale |
| --- | --- | --- |
| HTTP Framework | **FastAPI** (ASGI via Uvicorn) | Native Pydantic v2 validation, automatic OpenAPI 3.1 / Swagger UI (`/docs`, `/redoc`), dependency injection for auth/RBAC, and async SSE streaming (`StreamingResponse`). |
| Frontend Handling | **Headless API + Optional UI Consumer** | Decouple `/api/v1` completely from templates; keep `templates/index.html` + `static/app.js` updated to consume `/api/v1` (with API key header support) or disable via config flag. |
| Auth & Authorization | **API Key + Role-Based Scopes** | `X-API-Key` (or `Authorization: Bearer <key>`) mapped to tenant/principal and scopes (`customer`, `agent`, `admin`), enforcing strict resource ownership checks. |
| API Contract | **Versioned `/api/v1` + Standard Envelope** | Uniform error envelope (`code`, `message`, `details`, `request_id`), `X-Request-ID` correlation headers, CORS middleware, and paginated list responses (`items`, `total`, `limit`, `offset`). |
| ML & Service Reuse | **Preserve Core Engines, Refactor Interfaces** | Keep `ml/*` and `services/*` business logic intact while decoupling them from Flask globals and module-level seed imports. |

## Out of Scope (Milestone 1)

- Replacing SQLite with PostgreSQL or Redis (Milestone 1 hardens SQLite with WAL mode, `busy_timeout`, indexes, and clean repository interfaces so Postgres migration is straightforward later).
- Integrating live external courier/payment/telecom APIs beyond clean service/provider boundaries.
- Rebuilding the frontend in React/Next.js.

## Success Criteria

1. All existing chatbot, handoff, proactive outreach, survey, analytics, and retraining capabilities run on FastAPI under `/api/v1/*` with full OpenAPI schemas at `/docs`.
2. Every protected endpoint enforces API key authentication, role scopes (`customer`, `agent`, `admin`), and tenant/customer ownership checks (blocking cross-customer IDOR).
3. Customers, customer records (orders/accounts/policies), knowledge base docs/workflows, and runtime settings are manageable via CRUD APIs and persisted in SQLite.
4. All 9 existing behavioral test flows pass on the new FastAPI test client, expanded with auth, validation, error envelope, CRUD, security, and SSE tests.
