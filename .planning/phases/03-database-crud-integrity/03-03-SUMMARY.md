---
phase: 03-database-crud-integrity
plan: 03
status: complete
subsystem: orchestration-and-domain-integrity
tags: [transactions, localization, idempotency, handoffs, surveys, proactive-outreach, data-integrity]
requires:
  - 03-database-crud-integrity/03-02
provides:
  - 7-language escalated_followup localization templates and ChatbotOrchestrator follow-up localization
  - Atomic db.transaction() wrapping for ChatbotOrchestrator.handle_message, HandoffService, SurveyFeedbackService, and ProactiveOutreachEngine
  - Boundary-matched WorkflowEngine._find_record and (conversation_id, intent, record_id) execution idempotency
  - Resolved-handoff 409 CONFLICT guard (preserving claimed -> claimed) and DB-backed workflow lookup in HandoffService
  - Duplicate survey 409 CONFLICT propagation inside atomic SurveyFeedbackService.submit_survey
  - Comprehensive DATA-01..DATA-05 verification suite (tests/test_data_integrity.py) plus OpenAPI and Phase 3 RBAC matrix tests
affects:
  - phase-03-verification
tech-stack:
  added: []
  patterns: [pre-lock NLU/RAG/scoring before BEGIN IMMEDIATE, boundary-delimited record_id regex, workflow_executions idempotency, DatabaseConflictError -> DomainConflictError 409 mapping]
key-files:
  created:
    - tests/test_data_integrity.py
  modified:
    - ml/language.py
    - services/chatbot_orchestrator.py
    - services/workflow_engine.py
    - services/handoff_service.py
    - api/routers/handoffs.py
    - services/survey_feedback.py
    - api/routers/surveys.py
    - services/proactive_outreach.py
    - tests/test_api_v1.py
    - tests/test_security.py
decisions:
  - "Executed pure read, NLU, RAG retrieval, confidence scoring, and escalated-branch LLM response polishing before opening db.transaction() so external Gemini calls on escalations never hold SQLite's BEGIN IMMEDIATE write lock."
  - "Preserved claimed -> claimed handoff transitions while rejecting operations on resolved handoffs with DatabaseConflictError -> DomainConflictError (409 CONFLICT)."
  - "Did not modify static/app.js; UI integration remains scoped to Phase 5."
actuals:
  tokens: 39524
  tasks: 3
  commits: 2
  plan_head_before: 1b1b74d475e65af812dd4c75e3aea9d31712d791
  plan_head_after: 3ead862ed2fbec9c6a666b2eab86550836c78214
metrics:
  completed_date: 2026-12-18
---

# Phase 3 Plan 03: Domain Integrity, Atomic Orchestration & Verification Summary

**Plan:** `03-03-PLAN.md` (Wave 3)
**Status:** Complete (`ORCH_WF_LANG_OK`, `13/13` `test_data_integrity` tests passing, `40/40` full `unittest` suite passing)
**One-liner:** Hardened multi-step domain orchestration with atomic `db.transaction()` boundaries, 7-language escalated follow-ups, boundary-matched workflow record selection with execution idempotency, `409 CONFLICT` guards on resolved handoffs and duplicate surveys, and full `DATA-01`..`DATA-05` regression coverage.

## Delivered Artifacts

### Task 1: Localized Escalated Follow-ups, Atomic Orchestration & Workflow Idempotency
- `ml/language.py` — Added `"escalated_followup"` templates to `LOCALIZED_TEMPLATES` for all 7 supported languages (`en`, `es`, `fr`, `de`, `hi`, `bn`, `pt`).
- `services/chatbot_orchestrator.py` — Imported `uuid`; moved reads, PII masking, proactive context enrichment, sentiment/intent prediction, `turn_count` calculation, RAG retrieval, confidence scoring, and escalated-branch `adapter.polish_response` outside `with self.db.transaction():`; localized already-escalated follow-ups via `localize(detected_lang, "escalated_followup")`; wrapped all multi-step DB mutations atomically inside `with self.db.transaction():`; and passed `conversation_id=conv_id` to `self.workflows.execute(...)`.
- `services/workflow_engine.py` — Added boundary-aware `_find_record` matching full `record_id` (`(?<![A-Z0-9-]){rec_id}(?![A-Z0-9-])`) and trailing numeric suffixes (`-(\d{3,})$`) within `preferred_types` before fallback; added `conversation_id` parameter and `get_workflow_execution` / `record_workflow_execution` idempotency keyed by `(conversation_id, intent, record_id)`.

### Task 2: Handoff State Guards, Survey Conflict Handling & Atomic Proactive Outreach
- `services/handoff_service.py` — Replaced static `RESOLUTION_WORKFLOWS` import with `self.db.get_workflow(intent) or {}`; wrapped `escalate_conversation`, `claim_handoff`, and `send_agent_reply` inside `with self.db.transaction():`; raised `DatabaseConflictError` when `handoff["status"] == "resolved"` while preserving `claimed -> claimed` re-assignments and interim replies.
- `api/routers/handoffs.py` — Caught `DatabaseConflictError` in `claim_handoff` and `reply_handoff` and raised `DomainConflictError` (`409 CONFLICT`).
- `services/survey_feedback.py` & `api/routers/surveys.py` — Wrapped `SurveyFeedbackService.submit_survey` (`get_conversation`, `save_survey`, `add_feedback_record`) inside `with self.db.transaction():` and mapped `DatabaseConflictError` to `DomainConflictError` (`409 CONFLICT`) in `submit_survey` router.
- `services/proactive_outreach.py` — Wrapped per-alert duplicate check, `create_conversation`, `add_message`, and `create_proactive_alert` inside `with self.db.transaction():`.

### Task 3: Data Integrity, OpenAPI & RBAC Regression Coverage
- `tests/test_data_integrity.py` — Added 13 comprehensive tests verifying `DATA-01` (WAL/busy_timeout/synchronous/foreign_keys PRAGMAs, all 17 secondary/unique indexes, brownfield survey deduplication, nested `SAVEPOINT` + `reset_demo_data` rollback, mid-orchestration failure rollback, 12-request concurrent `ThreadPoolExecutor` SQLite writes), `DATA-02` (Customer & Record CRUD, `409`/`404`/`403`, cascade cleanup, customer API key revocation), `DATA-03` (KB/Workflow CRUD, live `KnowledgeRetriever.reload()`, empty-KB safety, `/demo/reset` restoration, live scorer/handoff sync), `DATA-04` (settings clamping, `422` non-finite rejection, restart persistence), and `DATA-05` (duplicate survey `409`, resolved handoff `409` preserving `claimed -> claimed`, `ORD-0987` boundary matching, workflow idempotency per conversation, and 7-language `escalated_followup`).
- `tests/test_api_v1.py` — Updated `expected_paths` in `test_openapi_and_docs_available` for Phase 3 routes (`/api/v1/customers/{customer_id}/records`, `/api/v1/customers/{customer_id}/records/{record_id}`, `/api/v1/kb/docs/{doc_id}`, `/api/v1/workflows`, `/api/v1/workflows/{intent}`, `/api/v1/settings`) and verified `409` `ErrorEnvelope` documentation.
- `tests/test_security.py` — Added `test_sec02_phase3_crud_and_settings_rbac_matrix` covering `(customer, agent, admin)` access controls across all new Phase 3 CRUD and settings routes plus cross-customer record isolation.

## Deviations from Plan

- Note on git commits: Task 1 (`436d53d`) and Task 2 (`3ead862`) commits were recorded on `main`; Task 3 test updates (`tests/test_data_integrity.py`, `tests/test_api_v1.py`, `tests/test_security.py`) and this summary remain uncommitted in the working tree per the protected-branch pre-commit guard (`HEAD` is on `main`).
- `static/app.js` was verified untouched (`git diff --name-only static/app.js` returned empty).

## Known Stubs

None.

## Verification

- **Task 1 Invariant Probe:** `ORCH_WF_LANG_OK` (all 7 `escalated_followup` translations unique & non-empty, `ORD-0987` boundary match, workflow execution idempotency).
- **Data Integrity Suite (`tests/test_data_integrity.py`):** `Ran 13 tests in 14.069s` — `OK`.
- **Full Test Suite (`python -m unittest discover -s tests -v`):** `Ran 40 tests in 57.879s` — `OK` (exit code 0).

## Self-Check: PASSED
