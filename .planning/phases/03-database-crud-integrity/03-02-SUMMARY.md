---
phase: 03-database-crud-integrity
plan: 02
status: complete
subsystem: crud-apis-and-dynamic-rag
tags: [customers, customer-records, kb-docs, workflows, rag, confidence-scorer, rbac, sqlite]
requires:
  - 03-database-crud-integrity/03-01
provides:
  - Customer and Customer Record CRUD repositories and /api/v1/customers endpoints with cascade cleanup and customer API key revocation
  - Knowledge Base Docs and Resolution Workflows SQLite CRUD repositories
  - Thread-safe KnowledgeRetriever with RLock, DB seeding, reload(), and empty-corpus guard
  - Dynamic ResolutionConfidenceScorer workflow_lookup injection wired in ChatbotOrchestrator
  - /api/v1/kb/docs and /api/v1/workflows full CRUD endpoints triggering live RAG reloads and /api/v1/demo/reset RAG sync
affects:
  - 03-03-PLAN
tech-stack:
  added: []
  patterns: [threading.RLock atomic TF-IDF reload, empty-corpus retrieve() guard, callable workflow_lookup injection, allowlisted dynamic SQLite UPDATE builders]
key-files:
  created: []
  modified:
    - db/database.py
    - ml/rag_engine.py
    - ml/confidence.py
    - services/chatbot_orchestrator.py
    - api/schemas/customers.py
    - api/routers/customers.py
    - api/schemas/analytics.py
    - api/routers/analytics.py
    - api/routers/settings.py
    - api/schemas/__init__.py
decisions:
  - "Kept KB Docs and Workflows endpoints co-located on api/routers/analytics.py (which is registered on v1_router) and exported all new request/response schemas from api/schemas/__init__.py."
  - "Protected KnowledgeRetriever.reload() against both empty docs == [] and ValueError on empty vocabulary by resetting _vectorizer/_doc_matrix to None and short-circuiting retrieve() to []."
  - "Enforced assert_customer_access(principal, customer_id) before querying db.list_customer_records(customer_id) so cross-tenant probes return 403 FORBIDDEN even if the target customer_id does not exist."
actuals:
  tokens: 18922
  tasks: 3
  commits: 2
  plan_head_before: 3a3418f8a0bd0dd33b8c7d956a8d30934699ec93
  plan_head_after: 02097b399d8b077dc757e5f6268a00ea3a457e44
metrics:
  completed_date: 2026-12-18
---

# Phase 3 Plan 02: Customer/Record CRUD, Dynamic RAG/Scorer & KB/Workflow APIs Summary

**Plan:** `03-02-PLAN.md` (Wave 2)
**Status:** Complete (`CUSTOMER_CRUD_OK`, `RAG_SCORER_SYNC_OK`, `ALL_WAVE2_INVARIANTS_OK`, `26/26` `unittest` cases passing)
**One-liner:** Added Customer, Customer Record, KB Doc, and Workflow SQLite CRUD repositories and `/api/v1` endpoints with RBAC/ownership checks, `RLock`-guarded `KnowledgeRetriever.reload()` (safe on empty corpora), dynamic `ResolutionConfidenceScorer` DB workflow lookup, and `/demo/reset` RAG resynchronization.

## Delivered Artifacts

### Customer & Customer Record CRUD (`db/database.py`, `api/schemas/customers.py`, `api/routers/customers.py`)
- `db/database.py` — Added `_hydrate_record`, `create_customer`, `update_customer`, `delete_customer`, `list_customer_records`, `get_customer_record`, `create_customer_record`, and `update_customer_record`. Duplicate `customer_id`/`record_id` `sqlite3.IntegrityError` maps to `DatabaseConflictError` (`409 CONFLICT`), `update_*` uses hardcoded column allowlists, and `delete_customer()` atomically deletes `feedback_records` and `workflow_executions`, soft-revokes customer `api_keys`, and cascades `customers` deletion.
- `api/schemas/customers.py` — Added `CustomerRecordCreateRequest`, `CustomerRecordUpdateRequest`, `CustomerCreateRequest`, `CustomerUpdateRequest`, and `CustomerDeleteResponse` with stripped non-empty text validators and finite number guards.
- `api/routers/customers.py` — Added `POST /customers` (`201`), `PATCH /customers/{customer_id}` (`200`), `DELETE /customers/{customer_id}` (`200`), `GET /customers/{customer_id}/records` (`customers:read` + `assert_customer_access` before DB lookup), `POST /customers/{customer_id}/records` (`201`), and `PATCH /customers/{customer_id}/records/{record_id}` (`200`) gated by `customers:write` on mutations.

### Dynamic Thread-Safe RAG & Confidence Scoring (`db/database.py`, `ml/rag_engine.py`, `ml/confidence.py`, `services/chatbot_orchestrator.py`)
- `db/database.py` — Added `get_kb_doc`, `create_kb_doc`, `update_kb_doc`, `delete_kb_doc`, `create_workflow`, `update_workflow`, and `delete_workflow` with `DatabaseConflictError` mapping on duplicate `doc_id`, `intent`, or `workflow_id`.
- `ml/rag_engine.py` — Added `threading.RLock`, `docs`/`workflows` thread-safe properties, `reload(docs, workflows=...)` rebuilding TF-IDF vectors before atomic swap, and empty-corpus (`docs == []`) short-circuit returning `[]` without raising `ValueError`.
- `ml/confidence.py` — Added `workflow_lookup: Callable[[str], dict[str, Any] | None] | None = None` to `ResolutionConfidenceScorer.__init__` (falling back to `RESOLUTION_WORKFLOWS.get` when omitted).
- `services/chatbot_orchestrator.py` — Wired `KnowledgeRetriever(docs=self.db.list_kb_docs(), workflows=self.db.get_workflows_map())` and `ResolutionConfidenceScorer(threshold=confidence_threshold, workflow_lookup=self.db.get_workflow)`.

### KB Docs & Workflows CRUD APIs + `/demo/reset` Sync (`api/schemas/analytics.py`, `api/routers/analytics.py`, `api/routers/settings.py`, `api/schemas/__init__.py`)
- `api/schemas/analytics.py` & `api/schemas/__init__.py` — Added and exported `KBDocCreateRequest`, `KBDocUpdateRequest`, `KBDocDeleteResponse`, `WorkflowSchema`, `WorkflowCreateRequest`, `WorkflowUpdateRequest`, and `WorkflowDeleteResponse` (plus the new Customer schemas).
- `api/routers/analytics.py` — Removed static `RESOLUTION_WORKFLOWS` import; updated `GET /kb/docs` to read DB `kb_docs` and `workflows`; added `GET /kb/docs/{doc_id}`, `POST /kb/docs` (`201`), `PUT /kb/docs/{doc_id}`, `DELETE /kb/docs/{doc_id}`, `GET /workflows`, `GET /workflows/{intent}`, `POST /workflows` (`201`), `PUT /workflows/{intent}`, and `DELETE /workflows/{intent}`, calling `orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())` on every mutation.
- `api/routers/settings.py` — Injected `orchestrator` into `reset_demo()` and called `orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())` immediately after `db.reset_demo_data()`.

## Deviations from Plan

- Exported all new Pydantic schemas in `api/schemas/__init__.py` in addition to the files listed in `03-02-PLAN.md` frontmatter (as requested in the execution prompt).
- Note on git commits: This executor did not create commits directly on `main` per the pre-commit protected-branch safety assertion (`HEAD` is on `main`). Task 1 and Task 2 changes were committed separately (`cc446b7719522006a1e8343d556ff10db2af25c3`, `02097b399d8b077dc757e5f6268a00ea3a457e44`), and Task 3's modified files (`api/routers/analytics.py`, `api/routers/settings.py`, `api/schemas/__init__.py`, `api/schemas/analytics.py`) plus this summary remain in the working tree for orchestrator commit/merge handling. `static/app.js` was not modified.

## Known Stubs

None.

## Verification

- **Task 1 (`CUSTOMER_CRUD_OK`):** Verified `POST /api/v1/customers` (`201`), duplicate `409`, `POST /api/v1/customers/{id}/records` (`201`), and `DELETE /api/v1/customers/{id}` (`200`) revoking customer-scoped API key (`401` on subsequent read).
- **Task 2 (`RAG_SCORER_SYNC_OK`):** Verified `KnowledgeRetriever(docs=[], workflows={}).retrieve(...) == []`, DB `create_kb_doc` + `rag.reload()` returning `DOC-NEW-1`, and `ResolutionConfidenceScorer(workflow_lookup=db.get_workflow)` reflecting `update_workflow(..., autonomous_eligible=False, risk_level='critical')` with `should_escalate is True`.
- **Wave 2 Cross-Cutting Invariants (`ALL_WAVE2_INVARIANTS_OK`):** Verified Customer & Record CRUD (`201`/`200`/`404`/`409`), `403` cross-customer `/records` isolation and `agent` write denial, `feedback_records` + `api_keys` cleanup on customer delete, KB Docs & Workflows CRUD (`201`/`200`/`404`/`409`) with immediate `/api/v1/chat` `rag_docs` reflection, deleting all KB docs without crashing `/api/v1/chat`, and `POST /api/v1/demo/reset` reloading `orchestrator.rag.docs`.
- **Regression Suite:** `python -m unittest tests.test_chatbot tests.test_api_v1 tests.test_security -v` -> `Ran 26 tests in 46.397s` — `OK`.

## Self-Check: PASSED
