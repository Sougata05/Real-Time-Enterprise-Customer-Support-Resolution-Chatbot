# Phase 3: Database Hardening, CRUD APIs & Domain Integrity - Research

**Researched:** 2026-12-18
**Domain:** Python 3.13 / SQLite 3.49.1 WAL & Unit-of-Work Transactions / FastAPI 0.168.2 + Pydantic 2.13.4 CRUD APIs / Dynamic RAG & Workflow Repositories / Domain State Integrity
**Confidence:** HIGH (every target module, schema, line range, SQLite PRAGMA, and installed runtime version verified directly in this session; existing 26-test `unittest` suite observed passing)

## Summary

Phase 3 replaces hardcoded startup-only data flows and non-atomic SQLite operations with hardened SQLite concurrency, re-entrant unit-of-work transactions (`DATA-01`), full Customer & Customer Record CRUD (`DATA-02`), database-backed Knowledge Base docs & Workflows with live thread-safe `KnowledgeRetriever` index reloads (`DATA-03`), persisted runtime settings (`DATA-04`), and four critical domain integrity fixes (`DATA-05`: unique surveys per conversation, handoff state transition guards, workflow record-ID matching & execution idempotency, and localized escalated follow-up messages across all 7 languages).

Codebase inspection uncovered seven critical implementation facts that shape the plan:
1. **`executescript()` implicit commit pitfall in `db/database.py`:** `SupportDatabase.reset_demo_data()` currently calls `conn.executescript(...)` (`db/database.py:241-252`). Python `sqlite3`'s `executescript()` issues an implicit `COMMIT` before running, which would break transaction atomicity if called inside `db.transaction()`. Replace `executescript()` in `reset_demo_data()` with sequential `conn.execute("DELETE FROM ...")` statements.
2. **WAL upgrade deadlock & PRAGMA scoping (`SQLite 3.49.1`):** `PRAGMA journal_mode = WAL` is database-persistent and should execute once during `_init_schema()`, whereas `PRAGMA busy_timeout = 5000`, `PRAGMA synchronous = NORMAL`, and `PRAGMA foreign_keys = ON` are per-connection and must run in `connect()` (`db/database.py:43-51`). Outermost `db.transaction()` must issue `BEGIN IMMEDIATE` rather than deferred `BEGIN` so write transactions honor `busy_timeout=5000` upfront instead of failing immediately with `SQLITE_BUSY` on a read-to-write lock upgrade.
3. **Orphaned rows on `DELETE /api/v1/customers/{customer_id}`:** While `customer_records`, `conversations`, `messages`, `handoffs`, `proactive_alerts`, and `surveys` declare `ON DELETE CASCADE` (`db/database.py:68-157`), `feedback_records` (`db/database.py:159-168`) has no foreign key and `api_keys` (`db/database.py:170-182`) intentionally omits a foreign key (so `POST /api/v1/demo/reset` preserves API keys). `delete_customer()` must explicitly delete matching `feedback_records` (before deleting `customers`, while `conversations` still exist) and soft-revoke customer-scoped `api_keys`.
4. **Module-level `PRODUCT_DOCS` / `RESOLUTION_WORKFLOWS` coupling spans 4 runtime modules:** `ml/rag_engine.py:10`, `ml/confidence.py:10`, `services/handoff_service.py:7`, and `api/routers/analytics.py:14` all import static constants from `data/seed_data.py` at import time. Moving these into `kb_docs` and `workflows` SQLite tables requires independent table checks in `seed_if_empty()` (because brownfield DBs already have `customers` rows) and a `threading.RLock`-protected `KnowledgeRetriever.reload(docs, workflows=...)` that also handles empty corpora (`docs == []`) without crashing `TfidfVectorizer`.
5. **`POST /api/v1/handoffs/{handoff_id}/claim` and `reply` must preserve `claimed -> claimed`:** Existing `tests/test_security.py:268-274` calls `claim` twice in sequence (`agent` then `admin`) and `reply(resolve_ticket=False)` twice on a `claimed` handoff. Rejecting transitions only when `handoff["status"] == "resolved"` (`409 Conflict` / `DomainConflictError`) fixes the resolved-ticket reopening bug (`CONCERNS.md:63-67`) while keeping existing RBAC matrix tests green.
6. **Workflow idempotency key scoping `(conversation_id, intent, record_id)`:** Existing `tests/test_security.py:639-661` sends identical `"where is order 1002"` requests without `conversation_id` (creating separate conversations). Keying `workflow_executions` on `UNIQUE(conversation_id, intent, record_id)` prevents duplicate credits/refunds within the same conversation while allowing separate conversations and optional `conversation_id=None` in unit tests.
7. **`static/app.js` must NOT be modified in Phase 3:** `tests/test_security.py:718` explicitly asserts `self.assertNotIn("/api/v1/", js)`. UI updates remain scoped to Phase 5 (`UI-02`).

**Primary recommendation:** Implement all Phase 3 hardening, CRUD repositories, dynamic RAG/workflow reloading, persisted settings, and domain integrity guards using Python 3.13 stdlib (`sqlite3`, `threading`, `re`, `json`, `uuid`), FastAPI `0.168.2`, and Pydantic `2.13.4` with zero new external dependencies.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| DATA-01 | Harden SQLite in `db/database.py` with `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, secondary indexes on foreign keys/status columns, and atomic transaction support for multi-step orchestration. | `PRAGMA journal_mode=WAL` in `_init_schema()`, per-connection `busy_timeout=5000`, `synchronous=NORMAL`, `foreign_keys=ON` in `connect()`, 12 secondary indexes across all runtime tables, and re-entrant `threading.local()` `db.transaction()` using `BEGIN IMMEDIATE` + `SAVEPOINT`. |
| DATA-02 | Add full CRUD endpoints for Customers (`POST/GET/PATCH/DELETE /api/v1/customers`) and Customer Records (`POST/GET/PATCH /api/v1/customers/{id}/records`). | Add `customers:write` scope (`admin` only) in `api/security.py`, `DomainConflictError` (`409 CONFLICT`) in `api/errors.py`, Pydantic v2 create/patch schemas, full customer + record CRUD in `api/routers/customers.py`, and explicit cascade cleanup for `feedback_records`, `workflow_executions`, and customer `api_keys` on `DELETE`. |
| DATA-03 | Move `PRODUCT_DOCS` and `RESOLUTION_WORKFLOWS` into SQLite-backed repositories with `GET/POST/PUT/DELETE /api/v1/kb/docs` and `/api/v1/workflows`, triggering `KnowledgeRetriever` index refresh on mutation. | `kb_docs` + `workflows` tables seeded independently when empty and on `reset_demo_data()`, `KnowledgeRetriever.reload(docs, workflows=...)` guarded by `threading.RLock`, `ResolutionConfidenceScorer` + `HandoffService` + `GET /api/v1/kb/docs` reading DB state, and `api/routers/kb.py` (or `analytics.py`) + `workflows` CRUD routes. |
| DATA-04 | Persist runtime settings (`confidence_threshold`, etc.) in a `system_settings` DB table so changes via `PATCH /api/v1/settings` survive restarts. | `system_settings` table (`key`, `value_json`, `updated_at`), `settings:read` + `settings:write` (`admin` only), `GET /api/v1/settings` & `PATCH /api/v1/settings` keeping `POST /api/v1/settings/threshold` as a persisted alias, and startup sync in `create_app()` / `ChatbotOrchestrator`. |
| DATA-05 | Fix integrity bugs: enforce `UNIQUE(conversation_id)` on `surveys`, validate handoff state transitions (prevent reopening `resolved` handoffs on claim/reply), add workflow record-ID matching & idempotency keys, and localize escalated follow-up messages. | `CREATE UNIQUE INDEX IF NOT EXISTS idx_surveys_conversation_unique ON surveys(conversation_id)` + `409 Conflict` on duplicate, `resolved` guard (`409 Conflict`) in `HandoffService.claim_handoff` & `send_agent_reply`, boundary-matched record-ID selection + `workflow_executions` table keyed by `(conversation_id, intent, record_id)`, and `localize(detected_lang, "escalated_followup")` across all 7 languages in `ml/language.py`. |
</phase_requirements>

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| WAL PRAGMAs, indexes, re-entrant `transaction()`, `workflow_executions`, `kb_docs`, `workflows`, `system_settings` persistence | Database (`db/database.py`) | — | SQLite repository owns schema migrations, `BEGIN IMMEDIATE` / `SAVEPOINT` unit-of-work state, unique constraints, and `DatabaseConflictError` detection. |
| Customer, Record, KB Doc, Workflow, Settings HTTP CRUD, RBAC scopes, & `409`/`404` mapping | API / Backend (`api/routers/*.py`, `api/schemas/*.py`, `api/security.py`, `api/errors.py`) | Database (`db/database.py`) | FastAPI routers enforce `customers:write`, `kb:read`/`kb:write`, `settings:read`/`settings:write`, validate Pydantic v2 payloads, and translate DB conflicts/missing entities to `409`/`404` `ErrorEnvelope` responses. |
| Live TF-IDF index reload & dynamic workflow lookup in scoring/RAG | ML Engine (`ml/rag_engine.py`, `ml/confidence.py`) | API / Backend (`api/routers/kb.py`, `api/routers/workflows.py`) | `KnowledgeRetriever` owns thread-safe `RLock` swapping of `TfidfVectorizer` + `doc_matrix`; `ResolutionConfidenceScorer` queries live workflows via injected lookup. |
| Atomic multi-step orchestration, record-ID matching, idempotency, handoff state machine, & localized escalation follow-ups | Domain Services (`services/chatbot_orchestrator.py`, `services/workflow_engine.py`, `services/handoff_service.py`, `services/survey_feedback.py`, `services/proactive_outreach.py`) | ML Localization (`ml/language.py`) | Domain services open `with self.db.transaction():` boundaries and enforce business invariants regardless of whether called via HTTP or Python unit tests. |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `sqlite3` (Python stdlib) | SQLite `3.49.1` / Python `3.13.5` `[VERIFIED: python -c / python --version]` | WAL journal mode, `busy_timeout`, `SAVEPOINT` transactions, `UNIQUE` constraints, secondary indexes | Already powers `SupportDatabase` (`db/database.py:10`); Milestone 1 explicitly scopes persistence to hardened SQLite (`PROJECT.md:37`). |
| `threading` (Python stdlib) | Python `3.13.5` `[VERIFIED: python --version]` | `threading.local()` for per-thread transaction stacks in `SupportDatabase` and `threading.RLock` for `KnowledgeRetriever.reload()` | Zero external dependencies; matches `InMemoryRateLimiter` (`api/rate_limit.py`) and `EventBus` (`services/event_bus.py:15`). |
| `fastapi` | `0.168.2` installed `[VERIFIED: python -c]` | Versioned `/api/v1` CRUD routers, `Security(...)` scope dependencies, `201`/`200` status codes | Existing HTTP framework (`api/app.py:8`). |
| `pydantic` | `2.13.4` installed `[VERIFIED: python -c]` | Request/response schemas for Customers, Customer Records, KB Docs, Workflows, Settings | Existing validation/OpenAPI layer (`api/schemas/*.py`). |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `scikit-learn` (`TfidfVectorizer`, `cosine_similarity`) | `>=1.6.0` (`requirements.txt:6`) | Rebuild KB document vector matrix inside `KnowledgeRetriever.reload()` | Triggered on `POST/PUT/DELETE /api/v1/kb/docs`, workflow mutations, and `POST /api/v1/demo/reset`. |
| `unittest` + `fastapi.testclient.TestClient` | Python `3.13.5` stdlib / `httpx` | Automated unit, concurrency, CRUD, and integrity tests | Project standard (`tests/test_chatbot.py`, `tests/test_api_v1.py`, `tests/test_security.py`). `pytest` is not installed `[VERIFIED: python -m pytest --version]`. |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `threading.local()` transaction stack on `SupportDatabase` | `contextvars.ContextVar` | All `SupportDatabase` methods and FastAPI handlers touching SQLite in this codebase are synchronous (`def`, not `async def`), running in AnyIO worker threads. `threading.local()` on `self` isolates both per-thread and per-`SupportDatabase`-instance without sharing a synchronous `sqlite3.Connection` across interleaved coroutines. |
| Raw SQLite + `db/database.py` repository methods | SQLAlchemy ORM + Alembic | Overkill for 11 SQLite tables and breaks Milestone 1's lightweight zero-migration-dependency repository style (`db/database.py`). |
| Rebuilding TF-IDF matrix on `kb_docs` write | Incremental matrix append | `kb_docs` has ~11–500 short policy documents; full `TfidfVectorizer.fit_transform` takes <5 ms and keeps IDF weights exact when docs are updated or deleted. |

**Installation:**
No new packages required; `requirements.txt` remains unchanged for Phase 3.

## Package Legitimacy Audit

> No new external packages are installed in Phase 3 (`DATA-01` through `DATA-05`). All database, concurrency, regex matching, CRUD validation, and TF-IDF index refresh primitives use Python 3.13 stdlib (`sqlite3`, `threading`, `re`, `json`, `uuid`) and already-installed `fastapi` (`0.168.2`), `pydantic` (`2.13.4`), and `scikit-learn`.

## Architecture Patterns

### System Architecture Diagram

```text
HTTP Request (X-API-Key / Bearer)
  │
  ▼
FastAPI Router (/api/v1/customers, /kb/docs, /workflows, /settings, /chat, /handoffs, /surveys)
  │  Security(require_scope(...)) + Pydantic v2 validation + assert_customer_access()
  ▼
Domain Services (ChatbotOrchestrator / HandoffService / SurveyFeedbackService / ProactiveOutreachEngine)
  │  1. Read & NLU/RAG/Confidence (KnowledgeRetriever RLock snapshot, live workflow lookup)
  │  2. with db.transaction():  ──► BEGIN IMMEDIATE (depth 0) / SAVEPOINT (depth >= 1)
  │       ├── db.create_conversation / add_message / update_conversation_state
  │       ├── WorkflowEngine.execute (boundary record-ID match + workflow_executions idempotency)
  │       └── HandoffService.escalate / SurveyFeedbackService.submit_survey
  │  3. Commit on clean exit / Rollback on exception
  ▼
SupportDatabase (SQLite WAL + busy_timeout=5000 + synchronous=NORMAL + foreign_keys=ON + Indexes)
  │
  ▼
On KB/Workflow/Settings Mutation ──► KnowledgeRetriever.reload() / Scorer.threshold sync + EventBus.publish()
```

### Recommended Project Structure
```text
db/
├── database.py              # WAL/PRAGMAs, indexes, transaction(), DatabaseConflictError, CRUD repos
api/
├── errors.py                # Add DomainConflictError (409 CONFLICT) & _HTTP_STATUS_CODES[409]
├── security.py              # Add customers:write, settings:read scopes to ROLE_SCOPES["admin"]
├── routers/
│   ├── __init__.py          # Register workflows_router; document 409 ErrorEnvelope on v1_router
│   ├── customers.py         # Add POST/PATCH/DELETE /customers & GET/POST/PATCH /customers/{id}/records
│   ├── analytics.py         # Read KB docs + workflows from DB; or split KB CRUD into api/routers/kb.py
│   ├── workflows.py         # GET/POST/PUT/DELETE /api/v1/workflows (or colocated in kb.py)
│   └── settings.py          # GET/PATCH /api/v1/settings + persisted POST /settings/threshold
├── schemas/
│   ├── customers.py         # CustomerCreateRequest, CustomerUpdateRequest, RecordCreate/Update, DeleteResponse
│   ├── analytics.py         # KBDocCreateRequest, KBDocUpdateRequest, KBDocDeleteResponse, Workflow schemas
│   └── settings.py          # SettingsResponse, SettingsUpdateRequest
ml/
├── rag_engine.py            # Thread-safe KnowledgeRetriever.reload(docs, workflows=...)
├── confidence.py            # Dynamic workflow_lookup injection (DB-backed) with seed fallback
└── language.py              # Add "escalated_followup" template to all 7 languages
services/
├── chatbot_orchestrator.py  # Atomic db.transaction(), pass conversation_id to WorkflowEngine, localized followup
├── workflow_engine.py       # Boundary record-ID matching + workflow_executions idempotency check
├── handoff_service.py       # Resolved-state guard (409) + DB workflow lookup + atomic transaction()
├── survey_feedback.py       # Duplicate survey conflict propagation + atomic transaction()
└── proactive_outreach.py    # Per-alert atomic transaction()
```

### Pattern 1: Re-Entrant Unit-of-Work Transaction (`SupportDatabase.transaction()`)
**What:** Track connection and nesting depth in `self._tx_local = threading.local()`. Outermost `transaction()` opens a connection with `BEGIN IMMEDIATE`, commits on success, rolls back on exception, and closes in `finally`. Nested `transaction()` calls use SQLite `SAVEPOINT`. Existing `with self.connect() as conn:` blocks detect `self._tx_local.conn` and reuse it without committing or closing prematurely.
**When to use:** Wrap every multi-step state transition (`ChatbotOrchestrator.handle_message`, `HandoffService.send_agent_reply`, `SurveyFeedbackService.submit_survey`, `ProactiveOutreachEngine.scan_and_notify` per alert, `SupportDatabase.delete_customer`, `SupportDatabase.reset_demo_data`).
**Example:**
```python
@contextmanager
def connect(self) -> Iterator[sqlite3.Connection]:
    active_conn: sqlite3.Connection | None = getattr(self._tx_local, "conn", None)
    if active_conn is not None:
        yield active_conn
        return

    conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = NORMAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

@contextmanager
def transaction(self) -> Iterator[sqlite3.Connection]:
    depth = getattr(self._tx_local, "depth", 0)
    if depth == 0:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("BEGIN IMMEDIATE")
        self._tx_local.conn = conn
        self._tx_local.depth = 1
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._tx_local.conn = None
            self._tx_local.depth = 0
            conn.close()
    else:
        conn = self._tx_local.conn
        sp_name = f"sp_{depth}"
        conn.execute(f"SAVEPOINT {sp_name}")
        self._tx_local.depth = depth + 1
        try:
            yield conn
            conn.execute(f"RELEASE SAVEPOINT {sp_name}")
        except Exception:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            conn.execute(f"RELEASE SAVEPOINT {sp_name}")
            raise
        finally:
            self._tx_local.depth = depth
```
*Source: Python 3.13 `sqlite3` transactional control + SQLite WAL `BEGIN IMMEDIATE` / `SAVEPOINT` semantics (verified against SQLite `3.49.1` in this session).*

### Pattern 2: Thread-Safe `KnowledgeRetriever.reload()` with Empty-Corpus Guard
**What:** Guard `self._docs`, `self._workflows`, `self._vectorizer`, and `self._doc_matrix` with `threading.RLock`. Build new vectors before swapping, and handle `docs == []` gracefully so deleting all KB docs never throws `ValueError: empty vocabulary`.
**When to use:** On startup in `ChatbotOrchestrator.__init__`, after `POST/PUT/DELETE /api/v1/kb/docs`, after `POST/PUT/DELETE /api/v1/workflows`, and after `POST /api/v1/demo/reset`.
**Example:**
```python
class KnowledgeRetriever:
    def __init__(
        self,
        docs: list[dict[str, Any]] | None = None,
        workflows: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._docs: list[dict[str, Any]] = []
        self._workflows: dict[str, dict[str, Any]] = {}
        self._vectorizer: TfidfVectorizer | None = None
        self._doc_matrix: Any = None
        self.reload(
            docs if docs is not None else list(PRODUCT_DOCS),
            workflows=workflows if workflows is not None else dict(RESOLUTION_WORKFLOWS),
        )

    @property
    def docs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._docs)

    def reload(
        self,
        docs: list[dict[str, Any]],
        workflows: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        snapshot_docs = [dict(d) for d in docs]
        corpus = [
            normalize_noisy_text(f"{d['title']} {d['content']} {d['intent']} {d['industry']}")
            for d in snapshot_docs
        ]
        if corpus:
            vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
            doc_matrix = vectorizer.fit_transform(corpus)
        else:
            vectorizer = None
            doc_matrix = None
        with self._lock:
            self._docs = snapshot_docs
            if workflows is not None:
                self._workflows = {k: dict(v) for k, v in workflows.items()}
            self._vectorizer = vectorizer
            self._doc_matrix = doc_matrix
```

### Pattern 3: Explicit Record-ID Matching + Idempotent `WorkflowEngine.execute()`
**What:** Match explicit `record_id` tokens (or unique trailing numeric IDs like `1002` / `0987` for `ORD-1002` / `ORD-0987` within `preferred_types`) in `user_text` before falling back to the first matching `record_type`. Record completed mutations in `workflow_executions` keyed by `UNIQUE(conversation_id, intent, record_id)`.
**When to use:** Every `WorkflowEngine.execute()` call in `services/workflow_engine.py`.
**Example:**
```python
def _find_record(
    customer: dict[str, Any],
    preferred_types: tuple[str, ...],
    user_text: str = "",
) -> dict[str, Any] | None:
    records = customer.get("records", [])
    if not records:
        return None
    upper_text = (user_text or "").upper()
    if upper_text:
        # 1. Exact boundary match on full record_id (preferring preferred_types first)
        for pool in ([r for r in records if r["record_type"] in preferred_types], records):
            for r in pool:
                rid = str(r["record_id"]).upper()
                if re.search(rf"(?<![A-Z0-9]){re.escape(rid)}(?![A-Z0-9])", upper_text):
                    return r
        # 2. Trailing numeric token match (e.g., "order 1002" -> "ORD-1002") within preferred_types
        for r in records:
            if r["record_type"] not in preferred_types:
                continue
            m = re.search(r"-(\d{3,})$", str(r["record_id"]).upper())
            if m and re.search(rf"(?<!\d){re.escape(m.group(1))}(?!\d)", upper_text):
                return r
    # 3. Default fallback: first matching record_type, else first record
    for r in records:
        if r["record_type"] in preferred_types:
            return r
    return records[0]
```

### Pattern 4: Domain Conflict Mapping (`409 CONFLICT`)
**What:** Define `DatabaseConflictError(Exception)` in `db/database.py` (keeping `db/` decoupled from FastAPI) and `DomainConflictError(DomainError)` (`status_code=409`, `code="CONFLICT"`) in `api/errors.py`. Map `DatabaseConflictError` to `DomainConflictError` in routers (or via a registered FastAPI exception handler in `register_exception_handlers`).
**When to use:** Duplicate `customer_id`, duplicate `record_id`, duplicate `doc_id`, duplicate `intent` or `workflow_id`, duplicate survey for `conversation_id`, and claiming/replying to a `resolved` handoff.

### Anti-Patterns to Avoid
- **Using `conn.executescript()` inside `transaction()`:** `sqlite3`'s `executescript()` issues an implicit `COMMIT` first, breaking rollback guarantees. Use individual `conn.execute(...)` calls in `reset_demo_data()`.
- **Using `ON DELETE CASCADE` on `api_keys.customer_id`:** `reset_demo_data()` deletes and re-inserts `customers`; a foreign-key cascade would wipe customer-scoped API keys (`tests/test_security.py:218-225` asserts `demo/reset` preserves them). Keep explicit key revocation inside `delete_customer()` instead.
- **Returning early in `seed_if_empty()` on `customers > 0` alone:** Existing SQLite files from Phases 1–2 have `customers` populated but zero `kb_docs` or `workflows`. Seed `customers`, `kb_docs`, and `workflows` independently if their table count is 0.
- **Blocking `claimed -> claimed` on handoffs:** `tests/test_security.py:268-274` exercises `claim` and `reply(resolve_ticket=False)` sequentially by `agent` and `admin`. Only reject operations when `handoff["status"] == "resolved"`.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Cross-thread lock contention handling | Custom Python `time.sleep` retry loop around `sqlite3.OperationalError` | SQLite `PRAGMA busy_timeout = 5000` + `PRAGMA journal_mode = WAL` + `BEGIN IMMEDIATE` | SQLite's native C-level busy handler waits incrementally up to 5000ms without spinning, and `BEGIN IMMEDIATE` prevents un-retriable write-upgrade `SQLITE_BUSY` deadlocks in WAL mode. |
| Customer/KB/Workflow input validation | Manual `isinstance`/dict `.get()` checks in routers | Pydantic v2 `BaseModel` + `field_validator` in `api/schemas/*.py` | Automatically generates OpenAPI 3.1 schemas and emits uniform `422 REQUEST_VALIDATION_ERROR` `ErrorEnvelope` responses (`api/errors.py:175-193`). |
| Survey duplicate detection via race-prone `SELECT` alone | Application-only `if get_survey(): raise` check | `UNIQUE(conversation_id)` / `CREATE UNIQUE INDEX IF NOT EXISTS idx_surveys_conversation_unique` + `sqlite3.IntegrityError` catch | Concurrent `POST /api/v1/surveys` requests race past a `SELECT`-only check; the SQLite unique index guarantees strict single-survey enforcement. |

**Key insight:** SQLite constraints (`UNIQUE`, `FOREIGN KEY ... ON DELETE CASCADE`, `PRAGMA busy_timeout`, `SAVEPOINT`) enforce structural invariants in C atomically—application-level checks alone fail under concurrent requests.

## Common Pitfalls

### Pitfall 1: Brownfield Database Migration for `UNIQUE(conversation_id)` on `surveys`
**What goes wrong:** Running `CREATE UNIQUE INDEX IF NOT EXISTS idx_surveys_conversation_unique ON surveys(conversation_id)` on an existing `.db` file that already accumulated duplicate survey rows raises `sqlite3.IntegrityError: UNIQUE constraint failed`.
**Why it happens:** `surveys` previously had no uniqueness constraint (`db/database.py:148-157`).
**How to avoid:** Inside `_init_schema()`, before creating `idx_surveys_conversation_unique`, deduplicate any legacy rows keeping the earliest submission (`DELETE FROM surveys WHERE rowid NOT IN (SELECT MIN(rowid) FROM surveys GROUP BY conversation_id)`).
**Warning signs:** Startup crash on existing `artifacts/support_chatbot.db` during `_init_schema()`.

### Pitfall 2: Holding SQLite `BEGIN IMMEDIATE` Lock Across External Gemini HTTP Calls
**What goes wrong:** If `ChatbotOrchestrator.handle_message` holds `with self.db.transaction():` while `self.adapter.polish_response(...)` executes a blocking network call to Gemini (`USE_EXTERNAL_LLM=true`, `ml/llm_adapter.py:60-77`), concurrent requests wait on the single SQLite writer lock and can hit `busy_timeout=5000`.
**Why it happens:** `BEGIN IMMEDIATE` acquires SQLite's reserved write lock immediately.
**How to avoid:** Execute pure read & NLU/RAG/scoring steps (`get_customer`, `get_conversation`, `detect_language`, `mask_pii`, `analyze_sentiment`, `intent_classifier.predict`, `rag.retrieve`, `scorer.score`) *before* opening `with self.db.transaction():`, and if `should_escalate` is `True`, also run `adapter.polish_response` before opening `db.transaction()`. Inside `db.transaction()`, run all mutations (`create_conversation`, `add_message`, `update_conversation_state`, `workflows.execute`, `handoffs.escalate_conversation`) together. (For non-escalated turns, `workflows.execute` produces `action_summary` needed by `polish_response`; keeping `polish_response` inside the transaction when `workflows.execute` ran guarantees an exception in NLG rolls back `customer_records` mutations as required by `CONCERNS.md:113`, while local offline NLG takes <1ms.)
**Warning signs:** `sqlite3.OperationalError: database is locked` under concurrent `/api/v1/chat` load when `USE_EXTERNAL_LLM=true`.

### Pitfall 3: RBAC & OpenAPI Contract Drift on New Endpoints
**What goes wrong:** Adding `PATCH /api/v1/customers/{id}` or `POST /api/v1/kb/docs` without checking `api/security.py` scopes or pagination rules breaks role boundaries (`SEC-02`) or collection envelopes (`API-05`).
**Why it happens:** `customer`, `agent`, and `admin` roles share several read scopes (`customers:read`, `kb:read`) while write operations (`customers:write`, `kb:write`, `settings:write`) must stay restricted.
**How to avoid:**
- `customers:read`: `customer` (own only via `assert_customer_access`), `agent` (all), `admin` (all). Keep `GET /api/v1/customers` restricted to `allowed_roles=("agent", "admin")` (`api/routers/customers.py:29`).
- `customers:write`: `admin` only (`POST/PATCH/DELETE /api/v1/customers`, `POST/PATCH /api/v1/customers/{customer_id}/records`).
- `kb:read`: `agent`, `admin` (`GET /api/v1/kb/docs`, `GET /api/v1/kb/docs/{doc_id}`, `GET /api/v1/workflows`, `GET /api/v1/workflows/{intent}`).
- `kb:write`: `admin` only (`POST/PUT/DELETE /api/v1/kb/docs`, `POST/PUT/DELETE /api/v1/workflows`).
- `settings:read` / `settings:write`: `admin` only (`GET /api/v1/settings`, `PATCH /api/v1/settings`, `POST /api/v1/settings/threshold`).
**Warning signs:** `agent` or `customer` keys returning `200` instead of `403 FORBIDDEN` on admin CRUD routes.

### Pitfall 4: Stale `KnowledgeRetriever` or `Scorer` State After Mutation / Reset
**What goes wrong:** Creating, updating, or deleting a KB doc, workflow, or running `POST /api/v1/demo/reset` updates SQLite, but `orchestrator.rag` or `orchestrator.scorer` continues serving stale in-memory data.
**Why it happens:** `KnowledgeRetriever` caches `docs`, `vectorizer`, `doc_matrix`, and `workflows` in memory (`ml/rag_engine.py:18-24`).
**How to avoid:** Every mutating endpoint (`POST/PUT/DELETE /api/v1/kb/docs`, `POST/PUT/DELETE /api/v1/workflows`, and `POST /api/v1/demo/reset`) must immediately call `orchestrator.rag.reload(db.list_kb_docs(), workflows=db.get_workflows_map())`. `ResolutionConfidenceScorer` must read workflows dynamically via `workflow_lookup=db.get_workflow` rather than caching them.
**Warning signs:** Newly `POST`ed KB doc appears in `GET /api/v1/kb/docs` but is never returned in `POST /api/v1/chat` `rag_docs`.

### Pitfall 5: `create_app(..., confidence_threshold=...)` Overriding vs Persisting Settings
**What goes wrong:** Existing tests pass `confidence_threshold=0.65` to `create_app()` (`tests/test_chatbot.py:32`, `tests/test_api_v1.py:33`, `tests/test_security.py:35`), while production restarts call `create_app(db_path=...)` with `confidence_threshold=None`.
**Why it happens:** `create_app` must support both explicit test overrides and DB-persisted restarts.
**How to avoid:** In `create_app()`:
1. Read `persisted = db.get_setting("confidence_threshold")`.
2. If `confidence_threshold is not None`: use `confidence_threshold` (and seed `system_settings` if `persisted is None`).
3. Else if `persisted is not None`: use `float(persisted)`.
4. Else: seed `db.set_setting("confidence_threshold", SETTINGS.confidence_threshold)` and use `SETTINGS.confidence_threshold`.
On `PATCH /api/v1/settings` and `POST /api/v1/settings/threshold`: clamp `0.30..0.95`, persist via `db.set_setting("confidence_threshold", clamped)`, update `orchestrator.scorer.threshold = clamped`, and publish `"threshold_updated"` on `event_bus`.

## Code Examples

### Localized `escalated_followup` Across All 7 Languages (`ml/language.py`)
```python
# Add to LOCALIZED_TEMPLATES in ml/language.py for all 7 supported languages:
# "en": "escalated_followup": "I've added your update directly to your live specialist's screen—they have your full context and will reply right away."
# "hi": "escalated_followup": "मैंने आपका अपडेट सीधे आपके लाइव विशेषज्ञ की स्क्रीन पर जोड़ दिया है—उनके पास आपकी पूरी जानकारी है और वे तुरंत जवाब देंगे।"
# "bn": "escalated_followup": "আমি আপনার আপডেটটি সরাসরি আপনার লাইভ বিশেষজ্ঞের স্ক্রিনে যোগ করেছি—তাঁর কাছে আপনার সম্পূর্ণ তথ্য রয়েছে এবং তিনি শীঘ্রই উত্তর দেবেন।"
# "es": "escalated_followup": "He añadido tu actualización directamente a la pantalla de tu especialista en vivo—ya tiene todo tu contexto y responderá enseguida."
# "fr": "escalated_followup": "J'ai transmis votre mise à jour directement sur l'écran de votre conseiller—il dispose de tout votre contexte et va vous répondre sans attendre."
# "de": "escalated_followup": "Ich habe Ihre Nachricht direkt auf den Bildschirm Ihres Live-Spezialisten weitergeleitet—er hat Ihren vollständigen Verlauf und antwortet sofort."
# "pt": "escalated_followup": "Adicionei sua atualização diretamente à tela do seu especialista ao vivo—ele já tem todo o seu contexto e responderá em seguida."
```
And in `services/chatbot_orchestrator.py:132-135`:
```python
bot_reply = localize(detected_lang, "escalated_followup")
```

### Complete Secondary Index Set (`db/database.py:_init_schema`)
```sql
CREATE INDEX IF NOT EXISTS idx_customer_records_customer ON customer_records(customer_id);
CREATE INDEX IF NOT EXISTS idx_conversations_customer ON conversations(customer_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_status ON conversations(status);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_handoffs_conversation ON handoffs(conversation_id);
CREATE INDEX IF NOT EXISTS idx_handoffs_status ON handoffs(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_handoffs_customer ON handoffs(customer_id);
CREATE INDEX IF NOT EXISTS idx_proactive_alerts_customer ON proactive_alerts(customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_proactive_alerts_lookup ON proactive_alerts(customer_id, record_id, issue_type);
CREATE UNIQUE INDEX IF NOT EXISTS idx_surveys_conversation_unique ON surveys(conversation_id);
CREATE INDEX IF NOT EXISTS idx_surveys_customer ON surveys(customer_id);
CREATE INDEX IF NOT EXISTS idx_feedback_unused ON feedback_records(used_in_training, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_feedback_conversation ON feedback_records(conversation_id);
CREATE INDEX IF NOT EXISTS idx_kb_docs_industry ON kb_docs(industry);
CREATE INDEX IF NOT EXISTS idx_kb_docs_intent ON kb_docs(intent);
CREATE INDEX IF NOT EXISTS idx_workflow_exec_lookup ON workflow_executions(conversation_id, intent, record_id);
```

### Handoff Resolved-State Guard (`services/handoff_service.py`)
```python
def claim_handoff(self, handoff_id: str, agent_name: str) -> dict[str, Any] | None:
    handoff = self.db.get_handoff(handoff_id)
    if not handoff:
        return None
    if handoff["status"] == "resolved":
        raise DatabaseConflictError(f"Handoff {handoff_id} is already resolved and cannot be claimed")
    return self.db.update_handoff(handoff_id, status="claimed", assigned_agent=agent_name)
```
(Same guard at the top of `send_agent_reply()` after `if not handoff: return None`, with the reply persistence wrapped in `with self.db.transaction():`.)

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| SQLite rollback journal (`DELETE`) + per-query commits | SQLite `WAL` + `busy_timeout=5000` + `BEGIN IMMEDIATE` / `SAVEPOINT` unit-of-work | Phase 3 (`DATA-01`) | Concurrent reads do not block writes; failed multi-step orchestration rolls back cleanly. |
| Import-time static `PRODUCT_DOCS` / `RESOLUTION_WORKFLOWS` | SQLite `kb_docs` & `workflows` CRUD + `RLock`-protected `KnowledgeRetriever.reload()` | Phase 3 (`DATA-03`) | Zero-restart policy and workflow updates via `/api/v1/kb/docs` and `/api/v1/workflows`. |
| In-memory `orchestrator.scorer.threshold` | `system_settings` SQLite table + `GET/PATCH /api/v1/settings` | Phase 3 (`DATA-04`) | Threshold changes survive app/process restarts. |

**Deprecated/outdated:**
- Direct runtime imports of `PRODUCT_DOCS` and `RESOLUTION_WORKFLOWS` in `ml/rag_engine.py`, `ml/confidence.py`, `services/handoff_service.py`, and `api/routers/analytics.py` are replaced by DB repositories (retaining `data/seed_data.py` solely as initial seed data and fallback defaults for standalone tests).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `PATCH /api/v1/customers/{customer_id}/records/{record_id}` is the intended REST path for updating a specific customer record under `DATA-02`. | Summary / Architecture Patterns | Low — if a client expects `record_id` in the body on `PATCH /api/v1/customers/{customer_id}/records`, both or path-param should be confirmed in the plan; path-param `{record_id}` matches `/api/v1/keys/{key_id}` and `/api/v1/kb/docs/{doc_id}` in this repo. |
| A2 | `POST /api/v1/demo/reset` preserves `system_settings` (alongside `api_keys`) while resetting `customers`, `customer_records`, `kb_docs`, `workflows`, and runtime conversation/handoff/survey/execution tables. | Summary / Pitfall 5 | Low — if `demo/reset` should also reset `confidence_threshold`, adding `DELETE FROM system_settings` is a 1-line change. |

## Open Questions

1. **Non-existent `intent` on `POST /api/v1/workflows` vs `WorkflowEngine` hardcoded branches**
   - What we know: `WorkflowEngine.execute` (`services/workflow_engine.py:62-258`) dispatches on 9 hardcoded autonomous `intent` strings and falls back to `resolved: False` for unknown intents (`lines 253-258`).
   - What's unclear: Creating a new workflow via `POST /api/v1/workflows` updates confidence scoring (`autonomous_eligible`, `risk_level`), RAG `workflow` metadata, and handoff `suggested_resolution` steps immediately, but cannot execute new side-effect code without a matching `WorkflowEngine` handler.
   - Recommendation: Document clearly in OpenAPI descriptions that custom workflow intents supply `steps`, `risk_level`, and `autonomous_eligible` metadata for RAG, scoring, and agent handoff SOPs, while `WorkflowEngine` falls back cleanly (`resolved: False`) for intents without a built-in automated action handler.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | All runtime & tests | ✓ | `3.13.5` `[VERIFIED: python --version]` | — |
| SQLite (`sqlite3`) | `SupportDatabase` WAL/SAVEPOINT/indexes | ✓ | `3.49.1` `[VERIFIED: python -c]` | — |
| FastAPI / Pydantic | CRUD routes & schemas | ✓ | `0.168.2` / `2.13.4` `[VERIFIED: python -c]` | — |
| `unittest` + `TestClient` | Test suite | ✓ | stdlib (`26` passing tests) `[VERIFIED: python -m unittest]` | — |
| `pytest` | Optional runner | ✗ | — | Use `python -m unittest discover -s tests -v` |

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | Python `unittest` (stdlib) + `fastapi.testclient.TestClient` |
| Config file | none (discovery via `-s tests`) |
| Quick run command | `python -m unittest tests.test_chatbot tests.test_api_v1 -v` |
| Full suite command | `python -m unittest discover -s tests -v` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DATA-01 | WAL/PRAGMA verification, secondary indexes present, atomic rollback on mid-orchestration failure, concurrent SQLite writes | unit/integration | `python -m unittest tests.test_data_integrity -v` | ❌ Wave 0 |
| DATA-02 | Customer & Record CRUD (`POST/GET/PATCH/DELETE`), `409` duplicate ID, `404` missing, RBAC (`admin` vs `agent`/`customer`), cascade cleanup | integration | `python -m unittest tests.test_data_integrity -v` | ❌ Wave 0 |
| DATA-03 | KB Docs & Workflows CRUD, `KnowledgeRetriever.reload()` live search update, empty-KB safety, `demo/reset` re-seeding, scorer/handoff live workflow sync | integration | `python -m unittest tests.test_data_integrity -v` | ❌ Wave 0 |
| DATA-04 | `GET/PATCH /api/v1/settings`, `POST /api/v1/settings/threshold` persistence across fresh `create_app(db_path=...)` restart | integration | `python -m unittest tests.test_data_integrity -v` | ❌ Wave 0 |
| DATA-05 | Duplicate survey `409`, resolved handoff claim/reply `409` (preserving `claimed -> claimed`), `ORD-0987` record matching, workflow idempotency, 7-lang escalated follow-up | unit/integration | `python -m unittest tests.test_data_integrity tests.test_chatbot -v` | ❌ Wave 0 (new) / ✅ (`test_chatbot.py`) |

### Sampling Rate
- **Per task commit:** `python -m unittest tests.test_chatbot tests.test_api_v1 -v`
- **Per wave merge:** `python -m unittest discover -s tests -v`
- **Phase gate:** Full suite (`tests/test_chatbot.py`, `tests/test_api_v1.py`, `tests/test_security.py`, `tests/test_data_integrity.py`) green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_data_integrity.py` — covers `DATA-01` through `DATA-05` (SQLite PRAGMAs/rollback/concurrency, Customer/Record/KB/Workflow CRUD, Settings restart persistence, Survey 409, Handoff 409, Record matching, Workflow idempotency, 7-language escalated follow-up)

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | Existing `APIKeyHeader` / `HTTPBearer` (`api/security.py:74-108`) on all new CRUD & settings routes |
| V3 Session Management | no | Stateless API keys; customer key revocation on `DELETE /api/v1/customers/{id}` prevents stale principal use |
| V4 Access Control | yes | `require_scope("customers:write")` / `require_scope("kb:write")` / `require_scope("settings:read"\|"settings:write")` (`admin` only) + `assert_customer_access` on `GET /customers/{id}/records` |
| V5 Input Validation | yes | Pydantic v2 schemas (`min_length`, `ge`/`le`, finite floats, allowed enum/status checks) + parameterized SQL queries (zero string-interpolated user values) |
| V6 Cryptography | no | Handled in Phase 2 (`hash_api_key`) |

### Known Threat Patterns for FastAPI + SQLite Stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| SQL injection in dynamic `UPDATE` field builders | Tampering | Allowlist column names in code (`fields.append("col = ?")`) and bind all values via `?` placeholders (`db/database.py:458-483`) |
| Cross-tenant record access (`GET /customers/{id}/records`) | Information Disclosure | Call `assert_customer_access(principal, customer_id)` before querying DB (`api/security.py:128-131`) |
| Duplicate survey / replay workflow credit abuse | Tampering / Repudiation | DB `UNIQUE(conversation_id)` on `surveys` and `UNIQUE(conversation_id, intent, record_id)` on `workflow_executions` |
| Orphaned active customer API keys after `DELETE /customers/{id}` | Elevation of Privilege | Soft-revoke `api_keys WHERE customer_id = ?` inside `delete_customer()` transaction |

## Sources

### Primary (HIGH confidence)
- Repository source files read directly in this session: `db/database.py`, `data/seed_data.py`, `ml/rag_engine.py`, `ml/confidence.py`, `ml/language.py`, `services/chatbot_orchestrator.py`, `services/workflow_engine.py`, `services/handoff_service.py`, `services/survey_feedback.py`, `services/proactive_outreach.py`, `api/app.py`, `api/security.py`, `api/errors.py`, `api/routers/customers.py`, `api/routers/analytics.py`, `api/routers/settings.py`, `api/routers/handoffs.py`, `api/routers/surveys.py`, `api/routers/__init__.py`, `api/schemas/*.py`, `tests/test_chatbot.py`, `tests/test_api_v1.py`, `tests/test_security.py`.
- Runtime verification commands executed in this session: `python --version` (`3.13.5`), `sqlite3.sqlite_version` (`3.49.1`), `fastapi.__version__` (`0.168.2`), `pydantic.__version__` (`2.13.4`), `PRAGMA` verification, and `python -m unittest discover -s tests -v` (26 tests passing).

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - verified installed Python, SQLite, FastAPI, Pydantic versions and test runner directly.
- Architecture: HIGH - every call site, schema, RBAC rule, and edge case traced directly in source files.
- Pitfalls: HIGH - brownfield survey deduplication, `executescript()` implicit commit, WAL `BEGIN IMMEDIATE`, `claimed -> claimed` test compatibility, and `static/app.js` Phase 5 boundary all verified against existing code/tests.

**Research date:** 2026-12-18
**Valid until:** 2027-01-17 (30 days — stable Python stdlib, SQLite, FastAPI, and Pydantic v2 stack)
