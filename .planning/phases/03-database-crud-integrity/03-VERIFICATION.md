---
phase: 03-database-crud-integrity
verified: 2026-12-18T07:15:00Z
status: passed
score: 18/18 must-haves verified
behavior_unverified: 0
overrides_applied: 0
---

# Phase 3: Database Hardening, CRUD APIs & Domain Integrity Verification Report

**Phase Goal:** Eliminate hardcoded startup-only data flows by exposing full Customer, Record, Knowledge Base, Workflow, and Settings CRUD APIs backed by hardened SQLite transactions.
**Verified:** 2026-12-18T07:15:00Z
**Status:** passed
**Re-verification:** No — initial verification

> Note: `gsd-tools.cjs` (`verification.fingerprint`) could not be invoked from the workspace sandbox (`EPERM` on path outside workspace), so `covered_digest` is omitted rather than hand-written.

---

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `SupportDatabase` initializes SQLite with `PRAGMA journal_mode=WAL` and sets `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys=ON` on every connection. | ✓ VERIFIED | `db/database.py:53-59` (`_open_connection`), `116` (`_init_schema`); verified by `test_data01_sqlite_pragmas_and_all_17_indexes`. |
| 2 | `SupportDatabase.transaction()` supports re-entrant `BEGIN IMMEDIATE` and `SAVEPOINT` nesting using `threading.local()`, rolling back all mutations atomically on any exception. | ✓ VERIFIED | `db/database.py:49,61-112`; verified by `test_data01_nested_savepoint_and_reset_rollback`. |
| 3 | `SupportDatabase.reset_demo_data()` uses sequential `conn.execute('DELETE FROM ...')` calls inside `transaction()` instead of `executescript()`, preserving `api_keys` and `system_settings`. | ✓ VERIFIED | `db/database.py:418-438`; verified by `test_data01_nested_savepoint_and_reset_rollback`, `test_data03_kb_and_workflow_crud_live_rag_empty_kb_and_reset`, and `test_sec01_api_keys_crud_revocation_and_reset_persistence`. |
| 4 | All 17 secondary and unique indexes (including `UNIQUE idx_surveys_conversation_unique` after brownfield deduplication) exist in SQLite. | ✓ VERIFIED | `db/database.py:296-319`; verified by `test_data01_sqlite_pragmas_and_all_17_indexes` and `test_data01_brownfield_survey_dedup_on_init`. |
| 5 | `system_settings`, `kb_docs`, `workflows`, and `workflow_executions` tables are created in `_init_schema()`, with `customers`, `kb_docs`, and `workflows` seeded independently when empty. | ✓ VERIFIED | `db/database.py:255-295,323-334`; verified by `test_data01_brownfield_survey_dedup_on_init`. |
| 6 | `GET /api/v1/settings`, `PATCH /api/v1/settings`, and `POST /api/v1/settings/threshold` require admin scopes and persist `confidence_threshold` in `system_settings` across fresh `create_app(db_path=...)` restarts. | ✓ VERIFIED | `api/security.py:55-56`, `api/schemas/settings.py:38-60`, `api/routers/settings.py:70-125`, `api/app.py:58-81`; verified by `test_data04_settings_persistence_across_restart` and `test_sec02_phase3_crud_and_settings_rbac_matrix`. |
| 7 | `DatabaseConflictError` and `DomainConflictError` map to HTTP `409 CONFLICT` with the uniform `ErrorEnvelope`. | ✓ VERIFIED | `db/database.py:39-40`, `api/errors.py:24,91-95,158-170`, `api/routers/__init__.py:26`; verified by `test_data02_*`, `test_data05_*`, `test_openapi_and_docs_available`. |
| 8 | Admins can create/update/delete customers (`POST/PATCH/DELETE /api/v1/customers`) and list/create/update records (`GET/POST/PATCH /api/v1/customers/{customer_id}/records`), while customer-role callers can read only their own records via `assert_customer_access`. | ✓ VERIFIED | `api/routers/customers.py:51-174`, `api/schemas/customers.py:22-154`, `db/database.py:484-705`; verified by `test_data02_customer_and_record_crud_cascade_and_key_revocation` and `test_sec02_phase3_crud_and_settings_rbac_matrix`. |
| 9 | Duplicate `customer_id`/`record_id` returns `409 CONFLICT`, missing customer/record returns `404 ENTITY_NOT_FOUND`, and `DELETE /api/v1/customers/{customer_id}` atomically removes `feedback_records`, `workflow_executions`, cascades child tables, and soft-revokes customer API keys. | ✓ VERIFIED | `db/database.py:484-610,637-672`, `api/routers/customers.py:96-173`; verified by `test_data02_customer_and_record_crud_cascade_and_key_revocation`. |
| 10 | `KnowledgeRetriever` is protected by `threading.RLock`, initializes from DB `kb_docs` and `workflows`, supports `reload(docs, workflows=...)`, and handles empty `docs == []` safely without raising `ValueError`. | ✓ VERIFIED | `ml/rag_engine.py:15-88`, `services/chatbot_orchestrator.py:31-34`; verified by `test_data03_kb_and_workflow_crud_live_rag_empty_kb_and_reset`. |
| 11 | `ResolutionConfidenceScorer` queries live workflows via injected `workflow_lookup=db.get_workflow` (falling back to `RESOLUTION_WORKFLOWS` when called standalone). | ✓ VERIFIED | `ml/confidence.py:36-45,68`, `services/chatbot_orchestrator.py:35-38`; verified by `test_data03_kb_and_workflow_crud_live_rag_empty_kb_and_reset`. |
| 12 | `GET/POST/PUT/DELETE /api/v1/kb/docs` and `/api/v1/workflows` persist mutations in SQLite and immediately trigger `orchestrator.rag.reload(...)` (as does `POST /api/v1/demo/reset`). | ✓ VERIFIED | `api/routers/analytics.py:32-33,53-223`, `api/routers/settings.py:140`; verified by `test_data03_kb_and_workflow_crud_live_rag_empty_kb_and_reset`. |
| 13 | All 7 languages (`en`, `hi`, `bn`, `es`, `fr`, `de`, `pt`) include an `escalated_followup` template in `ml/language.py`, and already-escalated conversations reply using `localize(detected_lang, 'escalated_followup')`. | ✓ VERIFIED | `ml/language.py:51,62,73,84,95,106,117`, `services/chatbot_orchestrator.py:98-146`; verified by `test_data05_escalated_followup_all_7_languages`. |
| 14 | `ChatbotOrchestrator.handle_message` runs read/NLU/RAG/scoring before opening `with self.db.transaction():`, wraps all multi-step DB mutations atomically, and passes `conversation_id` to `WorkflowEngine.execute`. | ✓ VERIFIED | `services/chatbot_orchestrator.py:50-204,204-314,267-273`; verified by `test_data01_mid_orchestration_failure_rollback` and `test_data01_concurrent_sqlite_writes`. |
| 15 | `WorkflowEngine._find_record` matches boundary-delimited `record_id` tokens (including trailing numeric suffixes like `ORD-0987`) before falling back to first preferred `record_type`, and `execute()` skips duplicate record mutations via `workflow_executions` keyed by `(conversation_id, intent, record_id)`. | ✓ VERIFIED | `services/workflow_engine.py:33-59,90-101,294-301`; verified by `test_data05_boundary_record_matching_ord_0987` and `test_data05_workflow_idempotency_per_conversation`. |
| 16 | `HandoffService` reads workflows from `db.get_workflow(intent)`, rejects claiming or replying to `resolved` handoffs with `DatabaseConflictError` (`409 CONFLICT`) while preserving `claimed -> claimed`, and wraps `send_agent_reply` inside `db.transaction()`. | ✓ VERIFIED | `services/handoff_service.py:30-46,95-180`, `api/routers/handoffs.py:56-59,84-93`; verified by `test_data05_handoff_resolved_409_and_claimed_to_claimed`. |
| 17 | Duplicate `POST /api/v1/surveys` for the same `conversation_id` returns `409 CONFLICT` inside an atomic `db.transaction()`, and `ProactiveOutreachEngine` wraps each alert + conversation + message creation inside `db.transaction()`. | ✓ VERIFIED | `services/survey_feedback.py:28-65`, `api/routers/surveys.py:33-42`, `services/proactive_outreach.py:63-101`; verified by `test_data05_survey_conflict_409`. |
| 18 | `tests/test_data_integrity.py` tests `DATA-01`..`DATA-05` and the full `unittest` suite passes with zero modifications to `static/app.js`. | ✓ VERIFIED | `python -m unittest discover -s tests -v`: 40/40 passed in 60.049s; `git diff --name-only static/app.js` is empty. |

**Score:** 18/18 must-haves verified (0 present, behavior-unverified)

---

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `db/database.py` | WAL/PRAGMAs, `transaction()`, `DatabaseConflictError`, 17 indexes, `system_settings`/`kb_docs`/`workflows`/`workflow_executions`, CRUD repositories | ✓ VERIFIED | 1656 lines; all tables, indexes, transactions, cascades, and CRUD methods substantive & wired. |
| `api/errors.py` | `DomainConflictError`, `409: "CONFLICT"`, `DatabaseConflictError` global handler | ✓ VERIFIED | Returns uniform `ErrorEnvelope` on 409 conflict. |
| `api/security.py` | `customers:write` & `settings:read` in `ROLE_SCOPES["admin"]` | ✓ VERIFIED | Lines 45, 55; customer/agent scopes preserved. |
| `api/app.py` | Startup sync of `confidence_threshold` from `system_settings` | ✓ VERIFIED | Lines 58-81; seeds when absent, restores when `confidence_threshold=None`. |
| `api/routers/__init__.py` | `409: {"model": ErrorEnvelope}` on `v1_router` | ✓ VERIFIED | Line 26. |
| `api/schemas/settings.py` | `SettingsResponse`, `SettingsUpdateRequest` | ✓ VERIFIED | Finite float validation on `confidence_threshold`. |
| `api/routers/settings.py` | `GET/PATCH /settings`, persisted `POST /settings/threshold`, `/demo/reset` RAG reload | ✓ VERIFIED | Clamps 0.30..0.95, persists via `db.set_setting`, reloads RAG on reset. |
| `api/schemas/customers.py` | Customer & Record Create/Update/Delete Pydantic schemas | ✓ VERIFIED | Stripped non-empty text validators and finite float checks. |
| `api/routers/customers.py` | Customer & Record CRUD endpoints with RBAC and ownership checks | ✓ VERIFIED | `assert_customer_access` runs prior to DB lookup on `GET /customers/{id}/records`. |
| `api/schemas/analytics.py` | KB Doc & Workflow CRUD schemas | ✓ VERIFIED | Risk level enum validation (`low`, `medium`, `high`, `critical`) and non-blank strings. |
| `api/routers/analytics.py` | KB Doc & Workflow CRUD endpoints calling `_reload_rag` | ✓ VERIFIED | Static `RESOLUTION_WORKFLOWS` import removed; DB-backed reads and writes. |
| `ml/rag_engine.py` | `KnowledgeRetriever` with `RLock`, `reload()`, empty-corpus safety | ✓ VERIFIED | Handles `docs == []` and empty vocabulary safely by returning `[]`. |
| `ml/confidence.py` | `ResolutionConfidenceScorer` with injectable `workflow_lookup` | ✓ VERIFIED | Queries live DB workflows when wired by orchestrator. |
| `ml/language.py` | `escalated_followup` template in all 7 languages | ✓ VERIFIED | Unique localized strings for `en`, `es`, `fr`, `de`, `hi`, `bn`, `pt`. |
| `services/chatbot_orchestrator.py` | DB-backed RAG/Scorer wiring, atomic `transaction()`, localized follow-ups | ✓ VERIFIED | Reads/NLU/RAG/scoring precede `with self.db.transaction():`; passes `conversation_id`. |
| `services/workflow_engine.py` | Boundary-matched `_find_record` & `(conversation_id, intent, record_id)` idempotency | ✓ VERIFIED | Checks `get_workflow_execution` and calls `record_workflow_execution`. |
| `services/handoff_service.py` | DB workflow lookup, resolved-state `DatabaseConflictError`, atomic `transaction()` | ✓ VERIFIED | Preserves `claimed -> claimed`, blocks `resolved` mutations with 409. |
| `api/routers/handoffs.py` | `DatabaseConflictError` -> `DomainConflictError` (409) | ✓ VERIFIED | Explicit conflict handling on `/claim` and `/reply`. |
| `services/survey_feedback.py` & `api/routers/surveys.py` | Atomic `submit_survey` & duplicate `409 CONFLICT` propagation | ✓ VERIFIED | Wrapped in `db.transaction()`; `DatabaseConflictError` -> `DomainConflictError`. |
| `services/proactive_outreach.py` | Per-alert atomic `db.transaction()` | ✓ VERIFIED | Wraps duplicate check + conversation + message + alert creation. |
| `tests/test_data_integrity.py`, `tests/test_api_v1.py`, `tests/test_security.py` | Phase 3 integrity, OpenAPI, and RBAC test coverage | ✓ VERIFIED | 13 new integrity tests + updated OpenAPI & Phase 3 RBAC matrix tests. |

---

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `api/routers/settings.py` | `db/database.py` | `db.get_setting_record` / `db.set_setting` | ✓ WIRED | Persists and retrieves `confidence_threshold`. |
| `api/app.py` | `db/database.py` | `db.get_setting('confidence_threshold')` | ✓ WIRED | Restores persisted threshold on restart. |
| `api/errors.py` | `db/database.py` | `@app.exception_handler(DatabaseConflictError)` | ✓ WIRED | Emits 409 `CONFLICT` `ErrorEnvelope`. |
| `api/routers/customers.py` | `db/database.py` | Customer & Record CRUD methods | ✓ WIRED | Full CRUD + cascade + API key revocation. |
| `api/routers/analytics.py` | `ml/rag_engine.py` | `orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())` | ✓ WIRED | Runs on every KB/workflow POST/PUT/DELETE and `/demo/reset`. |
| `services/chatbot_orchestrator.py` | `ml/confidence.py` | `ResolutionConfidenceScorer(workflow_lookup=self.db.get_workflow)` | ✓ WIRED | Live DB workflow changes affect escalation immediately. |
| `services/chatbot_orchestrator.py` | `services/workflow_engine.py` | `self.workflows.execute(..., conversation_id=conv_id)` | ✓ WIRED | Enables per-conversation idempotency. |
| `services/workflow_engine.py` | `db/database.py` | `get_workflow_execution` / `record_workflow_execution` | ✓ WIRED | Prevents duplicate credit/refund mutations on replay. |
| `services/handoff_service.py` | `db/database.py` | `db.get_workflow(intent)` & `DatabaseConflictError` | ✓ WIRED | Uses live workflow steps and blocks `resolved` handoff mutations. |

---

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `api/routers/settings.py` | `confidence_threshold`, `updated_at` | `system_settings` SQLite table | Yes | ✓ FLOWING |
| `api/routers/customers.py` | `customer`, `records` | `customers` & `customer_records` SQLite tables | Yes | ✓ FLOWING |
| `api/routers/analytics.py` | `docs`, `workflows` | `kb_docs` & `workflows` SQLite tables + live `KnowledgeRetriever` | Yes | ✓ FLOWING |
| `services/chatbot_orchestrator.py` | `rag_docs`, `assessment`, `workflow_result`, `handoff` | DB `kb_docs`, `workflows`, `customer_records`, `workflow_executions`, `handoffs` | Yes | ✓ FLOWING |

---

### Behavioral Spot-Checks & Full Test Suite

Executed directly in workspace:

- Command: `python -m unittest discover -s tests -v`
- Result: **Ran 40 tests in 60.049s — OK** (exit code `0`, 0 failures, 0 errors, 0 skips)
  - `tests/test_api_v1.py`: 7 tests passed (OpenAPI 3.1 paths incl. Phase 3 CRUD/settings & 409 responses, error envelopes, request ID, CORS, payload limit, pagination, UI toggle/SSE, escalated turn schema)
  - `tests/test_chatbot.py`: 12 tests passed (all end-to-end multilingual, RAG, sentiment, escalation, proactive, survey/retrain, and PII flows)
  - `tests/test_security.py`: 8 tests passed (SEC-01..SEC-06 + `test_sec02_phase3_crud_and_settings_rbac_matrix`)
  - `tests/test_data_integrity.py`: 13 tests passed (`DATA-01`..`DATA-05` comprehensive tests)

---

### Requirements Coverage

| Requirement | Source Plan(s) | Description | Status | Evidence |
|-------------|----------------|-------------|--------|----------|
| `DATA-01` | `03-01-PLAN`, `03-03-PLAN` | Harden SQLite in `db/database.py` with WAL, `busy_timeout=5000`, secondary indexes, and atomic transaction support for multi-step orchestration | ✓ SATISFIED | `_open_connection()`, `PRAGMA journal_mode=WAL`, 17 indexes, re-entrant `transaction()`, `reset_demo_data()` without `executescript()`, atomic orchestration across `ChatbotOrchestrator`, `HandoffService`, `SurveyFeedbackService`, and `ProactiveOutreachEngine`; 5 dedicated `test_data01_*` tests pass. |
| `DATA-02` | `03-02-PLAN` | Full CRUD endpoints for Customers (`POST/GET/PATCH/DELETE /api/v1/customers`) and Customer Records (`POST/GET/PATCH /api/v1/customers/{id}/records`) | ✓ SATISFIED | Endpoints in `api/routers/customers.py`, schemas in `api/schemas/customers.py`, DB methods + cascade/key-revocation in `db/database.py`; `test_data02_customer_and_record_crud_cascade_and_key_revocation` & RBAC matrix pass. |
| `DATA-03` | `03-01-PLAN`, `03-02-PLAN` | Move `PRODUCT_DOCS` and `RESOLUTION_WORKFLOWS` into SQLite-backed repositories with `GET/POST/PUT/DELETE /api/v1/kb/docs` and `/api/v1/workflows`, triggering `KnowledgeRetriever` index refresh on mutation | ✓ SATISFIED | `kb_docs` & `workflows` tables, CRUD endpoints in `api/routers/analytics.py`, `RLock`-guarded `KnowledgeRetriever.reload()` (empty-corpus safe), dynamic `ResolutionConfidenceScorer` & `HandoffService` DB lookups, `/demo/reset` RAG reload; `test_data03_*` passes. |
| `DATA-04` | `03-01-PLAN` | Persist runtime settings (`confidence_threshold`, etc.) in `system_settings` DB table so changes via `PATCH /api/v1/settings` survive restarts | ✓ SATISFIED | `system_settings` table, `GET/PATCH /api/v1/settings`, persisted `POST /api/v1/settings/threshold`, `create_app()` startup threshold sync; `test_data04_settings_persistence_across_restart` passes. |
| `DATA-05` | `03-01-PLAN`, `03-03-PLAN` | Fix integrity bugs: `UNIQUE(conversation_id)` on `surveys`, handoff state transitions (prevent reopening `resolved` handoffs), workflow record-ID matching & idempotency keys, localized escalated follow-up messages | ✓ SATISFIED | `idx_surveys_conversation_unique` + brownfield dedup + `409 CONFLICT`, `HandoffService` resolved-state `409` guard (preserving `claimed -> claimed`), `_find_record` boundary/numeric matching (`ORD-0987`), `workflow_executions` idempotency, 7-language `escalated_followup`; 5 dedicated `test_data05_*` tests pass. |

---

### Anti-Patterns & Advisories

- **Debt/Stub Markers:** None found (`TBD`, `FIXME`, `XXX`, `TODO`, `HACK`, `PLACEHOLDER` scan across `db/`, `ml/`, `services/`, `api/` returned zero markers).
- **UI Untouched:** `git diff --name-only static/app.js` is empty; frontend integration remains scoped to Phase 5.
- **Advisory 1 (Informational):** `SettingsResponse` and `SettingsUpdateRequest` in `api/schemas/settings.py` are imported directly by `api/routers/settings.py` and documented in OpenAPI, though not re-exported in `api/schemas/__init__.py` `__all__`.
- **Advisory 2 (Informational):** Custom workflows created via `POST /api/v1/workflows` dynamically update `KnowledgeRetriever`, `ResolutionConfidenceScorer`, and `HandoffService`, while `WorkflowEngine.execute()` maps autonomous record mutations via `_INTENT_RECORD_TYPES` for the 9 built-in actionable intents and routes unknown intents to specialist review (`resolved=False`).
- **Advisory 3 (Informational):** `proactive_alerts.conversation_id` does not declare an explicit SQLite `FOREIGN KEY` constraint, though `delete_customer()` cascades `proactive_alerts` rows via `FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE`.

---

### Gaps Summary

None. All Phase 3 requirements (`DATA-01` through `DATA-05`), roadmap deliverables, and plan must-haves are implemented, wired, and verified against the live codebase and full `unittest` suite (`40/40` passing).

---

_Verified: 2026-12-18T07:15:00Z_
_Verifier: the agent (gsd-verifier)_
