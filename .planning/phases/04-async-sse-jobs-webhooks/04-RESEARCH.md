# Phase 4: Async SSE Streaming, Background Retraining & Webhooks - Research

**Researched:** 2026-12-18
**Domain:** Python 3.13 / Async FastAPI `StreamingResponse` SSE (`asyncio.Queue` + `loop.call_soon_threadsafe`) / Non-blocking `202` Background Retraining Jobs & `IntentClassifier` Thread-Safe Swap / Outbound HMAC-SHA256 Webhooks via `httpx` with SSRF Protection
**Confidence:** HIGH (every target module, schema, line range, runtime version, `TestClient` SSE/background-task behavior, and the existing 40-test `unittest` suite were directly read or executed in this session)

## Summary

Phase 4 upgrades three synchronous or missing real-time/integration primitives to production-ready API behaviors: non-blocking async SSE streaming (`RT-01`), asynchronous background model retraining with a `202 Accepted` job tracker and thread-safe model swap (`RT-02`), and outbound HMAC-SHA256 webhook subscriptions with SSRF protection (`RT-03`).

Codebase inspection and live test execution uncovered six critical facts that directly shape the Phase 4 plan:
1. **Sync `EventBus.stream()` currently stalls tests for ~45 seconds and pins worker threads (`RT-01`):** Today `services/event_bus.py:16-62` uses `queue.Queue(maxsize=100)` and a blocking `q.get(timeout=heartbeat_seconds)` (`15.0s` default) inside `api/routers/stream.py:17-25` (`def stream_events`). When an SSE client disconnects cleanly without a new event arriving, the AnyIO threadpool worker stays blocked for up to `15.0s`. Running the existing 40-test suite in this session took `57.574s` (`[VERIFIED: python -m unittest]`), of which ~45s was spent waiting for the 3 SSE tests to time out. Upgrading `GET /api/v1/stream` to `async def stream_events` with `EventBus.stream_async()` (`asyncio.Queue` + `loop.call_soon_threadsafe`) cuts SSE disconnect cleanup to `~0.032s` (`[VERIFIED: python -c]`) while keeping sync `subscribe()` / `unsubscribe()` / `stream()` intact for `tests/test_chatbot.py:250-256` and `tests/test_security.py:559-574`.
2. **`asyncio.Queue` is not thread-safe — overflow drop-oldest must run on the event loop thread:** Sync `def` routers (`api/routers/chat.py:21`, `api/routers/handoffs.py:47,75`, `api/routers/proactive.py:51`, `api/routers/settings.py:83,104,128`) execute in AnyIO worker threads and call `event_bus.publish(...)`. The publisher must dispatch `loop.call_soon_threadsafe(self._enqueue_async, q, (event_type, payload))` so both `q.put_nowait()` and `asyncio.QueueFull` drop-oldest eviction execute on the subscriber's event loop thread, skipping closed loops (`loop.is_closed()` / `RuntimeError`).
3. **`TestClient.close()` does NOT run ASGI `lifespan` shutdown — `BackgroundTasks` avoids Windows thread/file races (`RT-02`, `RT-03`):** All existing test suites (`tests/test_chatbot.py:41-46`, `tests/test_api_v1.py:42-47`, `tests/test_security.py:66-70`) construct `self.client = TestClient(self.app)` without a `with` context manager and call `self.client.close()` before `shutil.rmtree(self.tmp_dir)`. Verified in this session (`[VERIFIED: python -c]`): `TestClient.close()` does not fire `lifespan` shutdown, whereas FastAPI `BackgroundTasks` completes cleanly inside the `TestClient` call lifecycle and executes *after* flushing `202 Accepted` / `200 OK` / `201 Created` under real `uvicorn`. Serializing retrain jobs inside `JobService` via `threading.Lock` + swapping `IntentClassifier.pipeline` and `training_stats` under `threading.RLock` (`ml/intent_model.py`) makes `BackgroundTasks` both production-non-blocking and deterministic in `unittest`.
4. **Existing tests assert HTTP `200` on `POST /api/v1/model/retrain` (`RT-02`):** Switching `POST /api/v1/model/retrain` to `202 Accepted` (`JobResponse`) intentionally updates three existing test assertions: `tests/test_chatbot.py:208-212` (status `200` and direct `newly_incorporated`/`model_stats` keys), `tests/test_security.py:288` (`(403, 403, 200)`), and `tests/test_security.py:791` (`self.assertEqual(retrain_1.status_code, 200)`).
5. **Avoid duplicate `handoff.escalated` webhooks on follow-up turns (`RT-03`):** In `services/chatbot_orchestrator.py:98-166`, follow-up messages on an already-escalated conversation return `result["handoff"] = existing_ho` (`line 162`). `api/routers/chat.py` must emit `handoff.escalated` only when a new handoff escalation occurred on that turn (not on follow-up turns for an existing `pending`/`claimed` handoff).
6. **`static/app.js` must remain untouched in Phase 4:** `tests/test_security.py:840` asserts `self.assertNotIn("/api/v1/", js)` (`[VERIFIED: tests/test_security.py:840]`). Frontend integration belongs exclusively to Phase 5 (`UI-02`).

**Primary recommendation:** Implement dual sync/async `EventBus` streaming (`RT-01`), SQLite `jobs` tracking + `IntentClassifier` `RLock` swap + `BackgroundTasks` `202` retraining (`RT-02`), and SQLite `webhooks` + `webhook_deliveries` with `httpx.AsyncClient`, SSRF IP/host validation (`follow_redirects=False`), and replay-resistant HMAC-SHA256 signatures (`RT-03`) using Python 3.13 stdlib (`asyncio`, `threading`, `hmac`, `hashlib`, `ipaddress`, `socket`, `urllib.parse`, `os`) and already-installed `fastapi` (`0.168.2`), `httpx` (`0.28.1`), `pydantic` (`2.13.4`), and `joblib` (`>=1.4.0`) with zero new dependencies.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| RT-01 | Upgrade `EventBus` and `GET /api/v1/stream` to async-compatible FastAPI `StreamingResponse` SSE with role/customer filtering and clean client disconnect handling. | `EventBus` adds `_async_subscribers` (`(loop, asyncio.Queue)`) + `stream_async()` catching `asyncio.CancelledError`/`GeneratorExit` with `finally` unsubscribe, `publish()` dispatches via `loop.call_soon_threadsafe(_enqueue_async, ...)`, existing sync `subscribe()`/`stream()` preserved; `GET /api/v1/stream` converted to `async def`. |
| RT-02 | Offload `POST /api/v1/model/retrain` to a background task/job tracker returning `202 Accepted` with a `GET /api/v1/jobs/{job_id}` status endpoint and thread-safe model swap. | `jobs` SQLite table (`queued\|running\|succeeded\|failed`), `IntentClassifier` `threading.RLock` + atomic `os.replace` `joblib` save so concurrent `predict()` never observes half-swapped state, `JobService` + `BackgroundTasks` returning `202` `JobResponse`, `GET /api/v1/jobs/{job_id}` guarded by `jobs:read` (`admin` scope). |
| RT-03 | Add outbound webhook subscription management (`POST/GET/DELETE /api/v1/webhooks`) with HMAC-SHA256 signatures for `handoff.escalated`, `handoff.resolved`, `proactive.alert_created`, and `survey.submitted` events. | `webhooks` + `webhook_deliveries` SQLite tables, `webhooks:read`/`webhooks:write` (`admin` scope), SSRF URL validator (`ALLOW_PRIVATE_WEBHOOKS` config flag, `follow_redirects=False`), `httpx.AsyncClient` delivery with bounded retries/timeout + `MockTransport` DI hook, and `X-ResolveAI-Signature: sha256=<hex>` over `f"{timestamp}.{raw_body}"`. |
</phase_requirements>

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Async SSE pub/sub, `asyncio.Queue` isolation, keepalive & disconnect cleanup | Services (`services/event_bus.py`) | API / Backend (`api/routers/stream.py`) | `EventBus` owns thread-safe fan-out across sync worker publishers and async SSE consumers; `stream.py` enforces `stream:read` RBAC and customer scoping. |
| Background job persistence, webhook subscriptions & delivery logs | Database (`db/database.py`) | — | `SupportDatabase` owns `jobs`, `webhooks`, and `webhook_deliveries` tables, indexes, and transactional status updates consistent with existing SQLite repositories. |
| Retrain job lifecycle (`queued -> running -> succeeded\|failed`) & concurrent ML inference safety | Services (`services/job_service.py`) & ML Engine (`ml/intent_model.py`) | API / Backend (`api/routers/surveys.py` / `jobs.py`) | `IntentClassifier` owns `RLock` around `pipeline`/`training_stats` swapping and atomic `joblib` persistence; `JobService` orchestrates retraining and emits SSE/job updates. |
| Outbound webhook SSRF validation, HMAC-SHA256 signing & bounded retry delivery | Services (`services/webhook_service.py`) | API / Backend (`api/routers/webhooks.py`, `chat.py`, `handoffs.py`, `proactive.py`, `surveys.py`) | `WebhookService` centralizes URL validation, payload canonicalization, HMAC signing, `httpx` delivery, and `webhook_deliveries` logging; routers trigger events via `BackgroundTasks`. |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `asyncio` + `threading` (Python stdlib) | Python `3.13.5` `[VERIFIED: python --version]` | `asyncio.Queue`, `loop.call_soon_threadsafe`, `asyncio.wait_for` for SSE; `threading.RLock` / `Lock` for `IntentClassifier` & `JobService` | Zero dependencies; `asyncio` runs natively on FastAPI/Uvicorn's event loop while `threading` matches existing `EventBus` (`services/event_bus.py:15`) and `KnowledgeRetriever` (`ml/rag_engine.py:23`). |
| `fastapi` + `starlette` | `fastapi 0.168.2`, `starlette 1.10.0` `[VERIFIED: python -c]` | `async def` `StreamingResponse` SSE (`RT-01`), `status_code=202` + `BackgroundTasks` (`RT-02`, `RT-03`) | Already powers `/api/v1` (`api/app.py:8`, `api/routers/stream.py:6`). |
| `httpx` | `0.28.1` installed `[VERIFIED: python -c]` | `httpx.AsyncClient` outbound webhook HTTP POST delivery (`timeout`, `follow_redirects=False`) and `httpx.MockTransport` for deterministic tests | Already listed in `requirements.txt:4` (`httpx>=0.28.1`) and installed (`0.28.1`). |
| `pydantic` | `2.13.4` installed `[VERIFIED: python -c]` | Request/response schemas for `JobResponse`, `WebhookCreateRequest`, `WebhookCreateResponse`, `WebhookSummarySchema`, `WebhookDeliverySchema` | Matches existing `api/schemas/*.py` v2 contracts. |
| `sqlite3` (Python stdlib) | SQLite `3.49.1` `[VERIFIED: python -c]` | `jobs`, `webhooks`, and `webhook_deliveries` tables in `SupportDatabase` | Matches Milestone 1 single-DB SQLite WAL architecture (`db/database.py:10,116`). |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `hmac` + `hashlib` + `secrets` (Python stdlib) | Python `3.13.5` | `whsec_` secret generation and HMAC-SHA256 webhook payload signatures | Already used in `db/database.py:5-9,31-36` for API key hashing. |
| `urllib.parse` + `ipaddress` + `socket` (Python stdlib) | Python `3.13.5` | SSRF scheme, hostname, and private/loopback/link-local IP blocking on webhook URLs | Zero dependencies; validates both registration-time URLs and DNS-resolved IPs. |
| `unittest` + `fastapi.testclient.TestClient` | Python `3.13.5` stdlib | Automated SSE, background retrain concurrency, RBAC, SSRF, and `MockTransport` webhook tests | Project standard (`tests/test_*.py`); `pytest` is not installed (`[VERIFIED: python -m unittest]`). |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Native `StreamingResponse` + `EventBus.stream_async()` | `sse-starlette` | `sse-starlette` adds a new external dependency when existing `EventBus` already formats SSE frames (`event: ...\ndata: ...\n\n` and `: keepalive\n\n`) expected by `tests/test_api_v1.py:335-336` and `tests/test_security.py:586-608`. |
| FastAPI `BackgroundTasks` + `JobService` | Detached `ThreadPoolExecutor` or Celery/Redis | `TestClient.close()` in existing tests (`tests/test_chatbot.py:45`, `tests/test_security.py:69`) does not trigger `lifespan` shutdown, so detached threads race with `shutil.rmtree(self.tmp_dir)` on Windows. `BackgroundTasks` flushes `202` before running under `uvicorn` and completes cleanly before `TestClient` exits. |
| `httpx.AsyncClient` with `MockTransport` DI | `requests` (`requirements.txt:13`) | `requests` is blocking sync I/O; `httpx.AsyncClient` is already installed (`0.28.1`), non-blocking in `BackgroundTasks`, and provides `httpx.MockTransport` for zero-monkeypatch unit testing. |

**Installation:**
No new packages required; `requirements.txt` remains unchanged for Phase 4.

## Package Legitimacy Audit

> No new external packages are installed in Phase 4 (`RT-01` through `RT-03`). All async streaming, locking, SSRF checks, HMAC signing, background task scheduling, and HTTP delivery use Python 3.13 stdlib and already-installed `fastapi` (`0.168.2`), `starlette` (`1.10.0`), `httpx` (`0.28.1`), `pydantic` (`2.13.4`), and `joblib`.

## Architecture Patterns

### System Architecture Diagram

```text
HTTP Request (X-API-Key / Bearer)
  │
  ├──► GET /api/v1/stream (async def, scope: stream:read)
  │       │  customer role -> customer_id = principal.customer_id
  │       ▼
  │    EventBus.stream_async() ◄── asyncio.Queue(maxsize=100) per client
  │       ▲                           ▲
  │       │ (clean disconnect:        │ loop.call_soon_threadsafe(_enqueue_async)
  │       │  CancelledError/finally)  │
  ├──► Sync Routers (/chat, /handoffs/*, /proactive/scan, /surveys, /settings, /demo/reset)
  │       │
  │       ├──► EventBus.publish(event_type, payload) ──► fans out to sync & async queues
  │       └──► BackgroundTasks ──► WebhookService.dispatch_event(...)
  │                                   │ 1. Query active webhooks matching event_type
  │                                   │ 2. SSRF re-check + Sign f"{ts}.{body}" (HMAC-SHA256)
  │                                   │ 3. httpx.AsyncClient.post(follow_redirects=False) + retries
  │                                   ▼ 4. Persist row in webhook_deliveries
  │
  └──► POST /api/v1/model/retrain (scope: model:retrain)
          │ 1. Create jobs row (status='queued')
          │ 2. BackgroundTasks.add_task(JobService.run_retrain_job, job_id)
          │ 3. Return HTTP 202 JobResponse immediately
          ▼
       JobService.run_retrain_job(job_id) [serialized by threading.Lock]
          │ 1. Mark job 'running' (started_at)
          │ 2. SurveyFeedbackService.retrain_from_feedback()
          │       └──► IntentClassifier.train(): fit outside lock, atomic swap under RLock + os.replace
          │ 3. Mark job 'succeeded' / 'failed' (completed_at, result_json / error_message)
          │ 4. Publish 'model_retrained' to EventBus
          ▼
       GET /api/v1/jobs/{job_id} (scope: jobs:read) ──► returns JobResponse
```

### Recommended Project Structure
```text
config.py                        # Add allow_private_webhook_urls, webhook_timeout_seconds, webhook_max_attempts
db/
└── database.py                  # Add jobs, webhooks, webhook_deliveries tables, indexes, & CRUD methods
ml/
└── intent_model.py              # Add threading.RLock swap + _train_lock + atomic os.replace joblib save
services/
├── event_bus.py                 # Keep sync stream()/subscribe(), add async stream_async() + loop.call_soon_threadsafe
├── job_service.py               # NEW: Retrain job queue/runner + IntentClassifier coordination + EventBus notify
└── webhook_service.py           # NEW: SSRF URL validator, HMAC-SHA256 signer, httpx.AsyncClient delivery + retries
api/
├── app.py                       # Wire JobService & WebhookService onto app.state; optional DI overrides for tests
├── dependencies.py              # Add get_job_service() and get_webhook_service()
├── security.py                  # Add "jobs:read", "webhooks:read", "webhooks:write" to ROLE_SCOPES["admin"]
├── routers/
│   ├── __init__.py              # Register jobs_router & webhooks_router
│   ├── stream.py                # Convert stream_events to async def using event_bus.stream_async()
│   ├── surveys.py               # Update POST /model/retrain -> 202 JobResponse; emit survey.submitted webhook
│   ├── jobs.py                  # NEW: GET /api/v1/jobs/{job_id} (and optional GET /api/v1/jobs)
│   ├── webhooks.py              # NEW: POST/GET/DELETE /api/v1/webhooks & GET /api/v1/webhooks/{id}/deliveries
│   ├── chat.py                  # Emit handoff.escalated webhook on new escalation only
│   ├── handoffs.py              # Emit handoff.resolved webhook when resolve_ticket=True
│   └── proactive.py             # Emit proactive.alert_created webhook per newly created alert
└── schemas/
    ├── jobs.py                  # NEW: JobResponse / JobResultSchema
    └── webhooks.py              # NEW: WebhookCreateRequest, WebhookCreateResponse, WebhookSummarySchema, WebhookDeliverySchema
```

### Pattern 1: Dual Sync/Async `EventBus` with Safe Cross-Thread Enqueue (`RT-01`)
**What:** Maintain both `self._subscribers: set[queue.Queue[...]]` (preserving sync `subscribe()`, `unsubscribe()`, `stream()`) and `self._async_subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[...]]]` on `EventBus`. `publish()` fans out to sync queues directly and dispatches async queues via `loop.call_soon_threadsafe(self._enqueue_async, q, item)`. `stream_async()` registers `(asyncio.get_running_loop(), asyncio.Queue(maxsize=100))`, yields the `"connected"` SSE frame, awaits `asyncio.wait_for(q.get(), timeout=heartbeat_seconds)`, filters by `customer_id`, catches `asyncio.CancelledError`/`GeneratorExit`, and removes the subscription in `finally`.
**When to use:** `GET /api/v1/stream` (`async def stream_events`) and all sync/async `event_bus.publish(...)` call sites.
**Example:**
```python
@staticmethod
def _enqueue_async(
    q: asyncio.Queue[tuple[str, dict[str, Any]]],
    item: tuple[str, dict[str, Any]],
) -> None:
    try:
        q.put_nowait(item)
    except asyncio.QueueFull:
        try:
            q.get_nowait()
            q.put_nowait(item)
        except asyncio.QueueEmpty:
            pass

def publish(self, event_type: str, payload: dict[str, Any]) -> None:
    with self._lock:
        sync_subs = list(self._subscribers)
        async_subs = list(self._async_subscribers)
    # ... existing sync_subs loop ...
    stale: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[tuple[str, dict[str, Any]]]]] = []
    for loop, aq in async_subs:
        if loop.is_closed():
            stale.append((loop, aq))
            continue
        try:
            loop.call_soon_threadsafe(self._enqueue_async, aq, (event_type, payload))
        except RuntimeError:
            stale.append((loop, aq))
    if stale:
        with self._lock:
            for sub in stale:
                self._async_subscribers.discard(sub)
```
*Source: Verified via Python `3.13.5` + FastAPI `0.168.2` `TestClient.stream()` probe in this session (`0.032s` disconnect cleanup, `0` leaked subscribers).*

### Pattern 2: `202 Accepted` Retrain Jobs & Lock-Free-Read `IntentClassifier` Swap (`RT-02`)
**What:** `IntentClassifier` uses `self._lock = threading.RLock()` for fast pointer swaps (`self.pipeline` and `self.training_stats`) and `self._train_lock = threading.Lock()` to serialize `train()` calls and atomic temp-file `os.replace()` saves. `predict()` snapshots `pipeline` under `self._lock` and executes `predict_proba` on that local reference so concurrent `/api/v1/chat` requests never block during the ~500ms `fit()`/`cross_val_score()` and never observe a half-swapped model. `POST /api/v1/model/retrain` inserts a `queued` job row, adds `job_service.run_retrain_job(job_id)` to `BackgroundTasks`, and returns HTTP `202` with `JobResponse`.
**When to use:** `POST /api/v1/model/retrain`, `GET /api/v1/jobs/{job_id}`, and `IntentClassifier.train()` / `predict()`.
**Example:**
```python
def predict(self, text: str) -> dict[str, Any]:
    with self._lock:
        pipeline = self.pipeline
    assert pipeline is not None
    normalized = normalize_noisy_text(text)
    probs = pipeline.predict_proba([normalized])[0]
    classes = list(pipeline.classes_)
    ...
```
And in `train()`:
```python
with self._train_lock:
    # Build & fit fresh pipeline + compute metrics + atomic joblib.dump via os.replace
    ...
    with self._lock:
        self.pipeline = pipeline
        self.training_stats = new_stats
    return dict(new_stats)
```

### Pattern 3: SSRF-Safe Outbound Webhooks with Replay-Resistant HMAC-SHA256 (`RT-03`)
**What:** Validate webhook URLs at creation (`POST /api/v1/webhooks`) and again before HTTP connect (unless `allow_private_webhook_urls=True` or a `MockTransport` is injected). Serialize the event envelope once (`bytes`) and sign `f"{timestamp}.{raw_body}".encode("utf-8")` with HMAC-SHA256. Deliver via `httpx.AsyncClient(timeout=timeout, follow_redirects=False, transport=self._transport)` inside `BackgroundTasks`, retrying transient network/5xx errors up to `max_attempts` and logging each delivery attempt summary in `webhook_deliveries`.
**When to use:** `POST/GET/DELETE /api/v1/webhooks`, `GET /api/v1/webhooks/{webhook_id}/deliveries`, and event hooks in `chat.py`, `handoffs.py`, `proactive.py`, and `surveys.py`.
**Headers contract:**
- `Content-Type: application/json`
- `X-ResolveAI-Event: <event_type>`
- `X-ResolveAI-Delivery-ID: <delivery_id>`
- `X-ResolveAI-Timestamp: <unix_epoch_seconds>`
- `X-ResolveAI-Signature: sha256=<hmac_sha256_hex>`

### Anti-Patterns to Avoid
- **Calling `asyncio.Queue.put_nowait()` or `get_nowait()` directly from a sync worker thread:** `asyncio.Queue` is not thread-safe; always marshal both overflow eviction and enqueue through `loop.call_soon_threadsafe(...)`.
- **Using `follow_redirects=True` on webhook `httpx.AsyncClient`:** A malicious webhook server returning `302 Location: http://169.254.169.254/latest/meta-data/` bypasses registration-time SSRF validation. Set `follow_redirects=False`.
- **Calling `socket.getaddrinfo()` strictly as a blocker on `.test` domains during offline tests:** `hooks.example.test` fails DNS in offline environments. Block literal private/loopback/link-local/reserved IPs and reserved names (`localhost`, `*.local`, `metadata.google.internal`) at registration, check `getaddrinfo` if resolvable, and enforce DNS->IP validation at delivery time when using live network transport.
- **Emitting `handoff.escalated` whenever `result.get("handoff")` is non-None:** Follow-up turns on an already-escalated conversation return `existing_ho` (`services/chatbot_orchestrator.py:162`). Only emit `handoff.escalated` when a new escalation transition occurs on that turn.
- **Exposing webhook `secret` in `GET /api/v1/webhooks`:** Return `secret` once on `POST /api/v1/webhooks` (`201`) like `api_keys` (`api/routers/keys.py:43`); return only masked preview or omit `secret` in `WebhookSummarySchema`.
- **Modifying `static/app.js` in Phase 4:** `tests/test_security.py:840` enforces `/api/v1/` absence from `static/app.js` until Phase 5 (`UI-02`).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Cross-thread async queue signaling | Polling `asyncio.sleep(0.1)` over a `queue.Queue` in `stream_async()` | `loop.call_soon_threadsafe` + `asyncio.Queue` + `asyncio.wait_for` | Polling wastes CPU and adds 100ms tail latency per event; `call_soon_threadsafe` wakes the waiting coroutine immediately with zero polling. |
| Outbound HTTP client & test mocking | `urllib.request` in threads or monkeypatching `socket` | `httpx.AsyncClient` + `httpx.MockTransport` | `httpx 0.28.1` is already installed (`requirements.txt:4`), handles timeouts/redirects natively (`follow_redirects=False`), and supports clean dependency-injected transport testing. |
| IP range classification for SSRF | Regex matching `"192.168."` or `"10."` strings | Python `ipaddress.ip_address(ip)` (`is_private`, `is_loopback`, `is_link_local`, `is_multicast`, `is_reserved`, `is_unspecified`) | Regexes miss IPv6 (`::1`, `fc00::/7`, `fe80::/10`), IPv4-mapped IPv6 (`::ffff:127.0.0.1`), and `172.16.0.0/12` boundaries. |
| Atomic ML artifact persistence | `joblib.dump(..., self.model_path)` directly over existing file | `joblib.dump` to temp file in same directory + `os.replace(tmp, self.model_path)` | Direct overwrite leaves a truncated `.joblib` file if a restart or crash occurs mid-write. |

**Key insight:** Combining `BackgroundTasks` with `JobService` / `WebhookService` and `RLock` model swapping uses FastAPI's native ASGI lifecycle so production requests never block while `TestClient` suites stay deterministic without dangling background threads.

## Common Pitfalls

### Pitfall 1: Breaking Existing `POST /api/v1/model/retrain` Tests (`200` -> `202`)
**What goes wrong:** `tests/test_chatbot.py:208-212`, `tests/test_security.py:288`, and `tests/test_security.py:791` currently assert `status_code == 200` and read `newly_incorporated` / `model_stats` directly from the `POST /api/v1/model/retrain` JSON response.
**Why it happens:** `RT-02` explicitly changes `/api/v1/model/retrain` to return `202 Accepted` with a job descriptor and moves completion metrics to `GET /api/v1/jobs/{job_id}`.
**How to avoid:** Update those three existing test assertions in the same plan/wave that switches `/api/v1/model/retrain` to `202`: verify `202` + `job_id`, then poll `GET /api/v1/jobs/{job_id}` in `test_chatbot.py` to assert `status == "succeeded"` and `result.newly_incorporated >= 1`.
**Warning signs:** `AssertionError: 202 != 200` in `test_chatbot.py` or `test_security.py`.

### Pitfall 2: Breaking Sync `EventBus` Unit Tests in `test_chatbot.py` and `test_security.py`
**What goes wrong:** Replacing `EventBus.subscribe()` / `EventBus.stream()` outright with async-only methods breaks `tests/test_chatbot.py:250-256` (calls `q = bus.subscribe()`, `q.get_nowait()`, `bus.unsubscribe(q)`) and `tests/test_security.py:559-574` (calls `gen = bus.stream(...)`, `next(gen)`, `gen.close()`).
**Why it happens:** Those tests instantiate `EventBus()` directly outside ASGI/asyncio.
**How to avoid:** Preserve `subscribe()`, `unsubscribe()`, and sync `stream()` on `EventBus`, and add `stream_async()` alongside them so `publish()` delivers to both subscriber sets.
**Warning signs:** `AttributeError: 'EventBus' object has no attribute 'subscribe'` or `TypeError: 'async_generator' object is not an iterator`.

### Pitfall 3: Returning `Retrain` / `Webhook` Mutated Objects or `secret` Leaks
**What goes wrong:** Returning `webhook["secret"]` in `GET /api/v1/webhooks`, or mutating `IntentClassifier.training_stats` in place while `GET /api/v1/health` or `GET /api/v1/analytics` serializes it concurrently.
**Why it happens:** FastAPI routes (`health.py:34`, `analytics.py:47`) read `intent_clf.training_stats` without locks, and `webhooks` table must store `secret` for HMAC signing.
**How to avoid:** Construct a fresh `training_stats` dict in `IntentClassifier.train()`, expose `get_training_stats()` returning a shallow copy under `self._lock`, and keep two Pydantic schemas: `WebhookCreateResponse` (includes `secret`, returned only on `POST /api/v1/webhooks`) and `WebhookSummarySchema` (excludes `secret`, used on `GET /api/v1/webhooks`).
**Warning signs:** Secret strings appearing in `GET /api/v1/webhooks` OpenAPI responses.

### Pitfall 4: Emitting `handoff.escalated` Repeatedly on Follow-Up Turns
**What goes wrong:** Sending a second message in an already-escalated conversation triggers `handoff.escalated` webhook again.
**Why it happens:** `ChatbotOrchestrator.handle_message` (`services/chatbot_orchestrator.py:162`) populates `result["handoff"]` with `existing_ho` on already-escalated turns.
**How to avoid:** Have `ChatbotOrchestrator.handle_message` (or `chat.py`) track whether a handoff was newly created (e.g., `escalated_now = not (conv is not None and conv["status"] == "escalated")` and/or check `HandoffService.escalate_conversation` didn't simply return an existing `pending`/`claimed` handoff), and emit `handoff.escalated` only on the initial escalation.
**Warning signs:** Multiple `handoff.escalated` deliveries in `webhook_deliveries` for the same `handoff_id`.

### Pitfall 5: `TestClient` vs Real `uvicorn` Behavior on `BackgroundTasks`
**What goes wrong:** Assuming `GET /api/v1/jobs/{job_id}` immediately returns `status == "queued"` in `TestClient` after `POST /api/v1/model/retrain`.
**Why it happens:** Verified in this session (`[VERIFIED: python -c]`): Starlette's `TestClient` executes `BackgroundTasks` before `client.post()` returns to the caller, so the `POST` response body has `status == "queued"`, while the subsequent `GET /api/v1/jobs/{job_id}` sees `status == "succeeded"` (or `"failed"`).
**How to avoid:** Assert `post_resp.status_code == 202` and `post_resp.json()["status"] == "queued"`, then poll `GET /api/v1/jobs/{job_id}` in a short loop (`status in ("succeeded", "failed")`) so tests pass cleanly under both `TestClient` and live `uvicorn`. Test the `"running"` transition and concurrent `predict()` safety directly via `JobService` + `ThreadPoolExecutor`.
**Warning signs:** Flaky assertions checking `get_job_resp.json()["status"] == "queued"` in `TestClient`.

## Code Examples

### Async SSE Endpoint (`api/routers/stream.py`)
```python
@router.get("/stream")
async def stream_events(
    request: Request,
    principal: Principal = Security(require_scope("stream:read")),
    _rate_limit: None = Depends(rate_limit("default")),
    event_bus: EventBus = Depends(get_event_bus),
) -> StreamingResponse:
    """Stream live EventBus notifications using async Server-Sent Events."""
    scoped_customer_id = principal.customer_id if principal.role == "customer" else None
    return StreamingResponse(
        event_bus.stream_async(
            customer_id=scoped_customer_id,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
```

### HMAC-SHA256 Canonical Signing (`services/webhook_service.py`)
```python
def sign_webhook_payload(secret: str, timestamp: int, raw_body: bytes) -> str:
    """Compute replay-resistant sha256=<hex> signature over '<timestamp>.<body>'."""
    message = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"
```

### SSRF URL Validator (`services/webhook_service.py`)
```python
def validate_webhook_url(url: str, *, allow_private: bool = False) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise DomainValidationError("Webhook URL must use http or https scheme")
    if not parsed.hostname or parsed.username or parsed.password:
        raise DomainValidationError("Webhook URL must include a valid host without credentials")

    host = parsed.hostname.lower()
    if not allow_private and (
        host in {"localhost", "metadata.google.internal"}
        or host.endswith(".localhost")
        or host.endswith(".local")
    ):
        raise DomainValidationError("Webhook URL host is not permitted")

    def _check_ip(ip_str: str) -> None:
        ip_obj = ipaddress.ip_address(ip_str)
        if not allow_private and (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise DomainValidationError("Webhook URL resolves to a restricted IP range")

    try:
        _check_ip(host)
        return parsed.geturl()
    except ValueError:
        pass  # Hostname is a domain name, not an IP literal.

    if not allow_private:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            for info in infos:
                _check_ip(info[4][0].split("%")[0])
        except socket.gaierror:
            # Allow unresolved hostnames at registration time when MockTransport or dynamic DNS is used;
            # live delivery re-validates DNS resolution before connecting.
            pass
    return parsed.geturl()
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Sync `queue.Queue` + threadpool `StreamingResponse` (`services/event_bus.py:16-62`) | Dual sync/async `EventBus` (`asyncio.Queue` + `loop.call_soon_threadsafe`) + `async def` `/stream` | Phase 4 (`RT-01`) | Zero pinned worker threads per SSE client; instant disconnect cleanup (`~0.03s` vs `15s`). |
| Synchronous blocking `POST /api/v1/model/retrain` (`api/routers/surveys.py:47-54`) | `202 Accepted` `JobResponse` + `jobs` SQLite table + `GET /api/v1/jobs/{job_id}` + `RLock` model swap | Phase 4 (`RT-02`) | Non-blocking HTTP retraining without dropping or corrupting concurrent `/api/v1/chat` inference. |
| SSE-only in-memory notifications | Persistent HMAC-SHA256 webhook subscriptions + `webhook_deliveries` log + SSRF protection | Phase 4 (`RT-03`) | External systems receive durable signed notifications for escalations, resolutions, alerts, and surveys. |

**Deprecated/outdated:**
- Direct synchronous `RetrainResponse` (`newly_incorporated`, `model_stats`) returned inline from `POST /api/v1/model/retrain` (`api/schemas/surveys.py:65-69`) is superseded by `JobResponse` (`status: "queued"` -> `"succeeded"` with `result` on `GET /api/v1/jobs/{job_id}`).

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Custom webhook signature/metadata header names `X-ResolveAI-Signature`, `X-ResolveAI-Event`, `X-ResolveAI-Delivery-ID`, and `X-ResolveAI-Timestamp` (signed over `f"{timestamp}.{raw_body}"`) fit the platform's branding and `RT-03` requirement. | Architecture Patterns / Code Examples | Low — no existing webhook consumers exist in the repo; planner can lock exact header names in `04-PLAN.md` and OpenAPI docs. |
| A2 | `POST /api/v1/demo/reset` preserves `webhooks` and `jobs` (like `api_keys` and `system_settings`) rather than deleting webhook subscriptions on demo data reset. | Architecture Patterns | Low — if demo reset should purge `webhook_deliveries` or `jobs`, adding them to `reset_demo_data()` table list is trivial. |
| A3 | New admin-only RBAC scopes `"jobs:read"`, `"webhooks:read"`, and `"webhooks:write"` restrict job polling and webhook management to `admin` keys (`403 FORBIDDEN` for `customer`/`agent`). | Phase Requirements / Security Domain | Low — matches `model:retrain`, `settings:read`, and `keys:read` placement in `api/security.py:41-63`. |
| A4 | Bounded webhook delivery defaults to `timeout=5.0s` and `max_attempts=3` (configurable/overridable for fast unit tests). | Summary / Architecture Patterns | Low — standard defaults for synchronous-background `httpx` dispatch without stalling workers. |

## Open Questions

1. **Webhook URL `http://` vs `https://` in default production mode**
   - What we know: `RT-03` specifies outbound webhook subscriptions and HMAC-SHA256 signatures without mandating HTTPS-only. Local dev/test webhook receivers often use `http://127.0.0.1:<port>` when `ALLOW_PRIVATE_WEBHOOKS=true` or `https://hooks.example.test/...` with `MockTransport`.
   - What's unclear: Should non-private `http://` URLs be allowed by default, or gated behind a flag?
   - Recommendation: Allow both `http` and `https` schemes while blocking private/loopback/link-local IPs by default (`ALLOW_PRIVATE_WEBHOOKS=false`), since HMAC-SHA256 signatures still authenticate payloads and internal/localhost test receivers can opt in via `ALLOW_PRIVATE_WEBHOOKS=true`.

2. **Should `GET /api/v1/jobs` list jobs in addition to `GET /api/v1/jobs/{job_id}`?**
   - What we know: `RT-02` explicitly asks for `GET /api/v1/jobs/{job_id}`.
   - Recommendation: Implement `GET /api/v1/jobs/{job_id}` (required) and optionally `GET /api/v1/jobs` (`PaginatedResponse[JobResponse]`, matching `API-05`) if minimal extra code.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | All runtime & tests | ✓ | `3.13.5` `[VERIFIED: python --version]` | — |
| FastAPI / Starlette | Async SSE & `BackgroundTasks` | ✓ | `0.168.2` / `1.10.0` `[VERIFIED: python -c]` | — |
| `httpx` | Outbound webhook delivery & `MockTransport` | ✓ | `0.28.1` `[VERIFIED: python -c]` | — |
| SQLite (`sqlite3`) | `jobs`, `webhooks`, `webhook_deliveries` | ✓ | `3.49.1` `[VERIFIED: python -c]` | — |
| `unittest` + `TestClient` | Test suite | ✓ | stdlib (`40` passing tests) `[VERIFIED: python -m unittest]` | — |
| `pytest` | Optional runner | ✗ | — | Use `python -m unittest discover -s tests -v` |

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | Python `unittest` (stdlib) + `fastapi.testclient.TestClient` + `httpx.MockTransport` |
| Config file | none (discovery via `-s tests`) |
| Quick run command | `python -m unittest tests.test_chatbot tests.test_api_v1 -v` |
| Full suite command | `python -m unittest discover -s tests -v` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| RT-01 | `EventBus.stream_async()` fan-out from sync `publish()`, queue overflow drop-oldest, customer isolation, keepalive, clean disconnect unsubscribe (`subs == 0`), sync `EventBus.stream()` backward compatibility | unit/integration | `python -m unittest tests.test_realtime_webhooks tests.test_security tests.test_api_v1 -v` | ❌ Wave 0 (`test_realtime_webhooks.py`) / ✅ (`test_security.py`, `test_api_v1.py`) |
| RT-02 | `POST /api/v1/model/retrain` `202 Accepted`, `GET /api/v1/jobs/{job_id}` polling + `404` missing + RBAC (`admin` only), `queued -> running -> succeeded/failed` transitions, concurrent `IntentClassifier.predict()` during `train()` | unit/integration | `python -m unittest tests.test_realtime_webhooks tests.test_chatbot tests.test_security -v` | ❌ Wave 0 / ✅ (update `test_chatbot.py`, `test_security.py`) |
| RT-03 | `POST/GET/DELETE /api/v1/webhooks` + `GET /deliveries`, RBAC (`admin` only), secret hidden on list, SSRF rejection (`127.0.0.1`, `localhost`, `169.254.169.254`, `10.0.0.1`, `file://`), HMAC-SHA256 signature verification (`X-ResolveAI-*`), retry on 5xx, all 4 event triggers (`handoff.escalated` once per escalation, `handoff.resolved`, `proactive.alert_created`, `survey.submitted`) | unit/integration | `python -m unittest tests.test_realtime_webhooks -v` | ❌ Wave 0 (`test_realtime_webhooks.py`) |

### Sampling Rate
- **Per task commit:** `python -m unittest tests.test_realtime_webhooks tests.test_chatbot -v`
- **Per wave merge:** `python -m unittest discover -s tests -v`
- **Phase gate:** Full suite green before `/gsd-verify-work` (and noticeably faster than current `57.6s` once SSE `stream_async()` eliminates 15s disconnect stalls)

### Wave 0 Gaps
- [ ] `tests/test_realtime_webhooks.py` — covers `RT-01` (async SSE & disconnect cleanup), `RT-02` (`202` jobs, RBAC, concurrent `predict` during `train`), and `RT-03` (webhook CRUD, SSRF blocks, HMAC-SHA256 verification, retries, and all 4 domain event triggers).
- [ ] Update existing `200` -> `202` assertions in `tests/test_chatbot.py:208-212` and `tests/test_security.py:288,791`, plus add new paths to `tests/test_api_v1.py:57-83`.

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | Existing `APIKeyHeader` / `HTTPBearer` (`api/security.py:76-110`) on `/api/v1/stream`, `/api/v1/jobs/*`, and `/api/v1/webhooks/*`. |
| V3 Session Management | no | Stateless API keys; SSE connections bind `scoped_customer_id` from validated `Principal` at connect time. |
| V4 Access Control | yes | `stream:read` + `principal.customer_id` filtering on SSE; `admin`-only `model:retrain`, `jobs:read`, `webhooks:read`, `webhooks:write`. |
| V5 Input Validation | yes | Strict SSRF URL validation (scheme, host, IP range checks, `follow_redirects=False`) + Pydantic v2 event-name allowlist (`handoff.escalated`, `handoff.resolved`, `proactive.alert_created`, `survey.submitted`). |
| V6 Cryptography | yes | `secrets.token_urlsafe(32)` for generated webhook secrets and `hmac.new(..., hashlib.sha256)` signed over `f"{timestamp}.{body}"`; webhook secrets omitted from `GET /api/v1/webhooks` responses. |

### Known Threat Patterns for Async SSE, Jobs & Webhooks

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Server-Side Request Forgery (SSRF) via webhook URL or HTTP 302 redirect | Information Disclosure / Tampering | Block `localhost`, `127.0.0.0/8`, `169.254.0.0/16`, RFC1918/IPv6 private ranges, and non-HTTP schemes; re-check DNS before live connect; set `follow_redirects=False` on `httpx.AsyncClient`. |
| Cross-tenant data leak on SSE `/api/v1/stream` | Information Disclosure | Force `customer_id = principal.customer_id` when `principal.role == "customer"` and drop events missing a matching `customer_id`. |
| Webhook payload spoofing / replay | Spoofing / Tampering | Sign `f"{timestamp}.{raw_body}"` with HMAC-SHA256 (`X-ResolveAI-Signature: sha256=...`) and emit `X-ResolveAI-Timestamp` + `X-ResolveAI-Delivery-ID`. |
| Webhook secret exposure via list API | Information Disclosure | Return plaintext `secret` only once in `201` `WebhookCreateResponse`; exclude from `GET /api/v1/webhooks`. |
| Unbounded SSE / retrain DoS | Denial of Service | Bounded `asyncio.Queue(maxsize=100)` with drop-oldest eviction; existing `rate_limit("retrain")` (`config.py:66`) + `JobService` lock serialization. |

## Sources

### Primary (HIGH confidence)
- Repository source files read in full in this session:
  - `services/event_bus.py:1-62`
  - `api/routers/stream.py:1-31`
  - `api/routers/surveys.py:1-54`
  - `services/survey_feedback.py:1-78`
  - `ml/intent_model.py:1-222`
  - `services/handoff_service.py:1-180`
  - `services/proactive_outreach.py:1-103`
  - `services/chatbot_orchestrator.py:1-332`
  - `api/routers/chat.py:1-59`
  - `api/routers/handoffs.py:1-114`
  - `api/routers/proactive.py:1-68`
  - `api/app.py:1-136`
  - `api/dependencies.py:1-59`
  - `api/security.py:1-133`
  - `db/database.py:1-1656`
  - `config.py:1-107`
  - `tests/test_chatbot.py:1-268`, `tests/test_api_v1.py:1-367`, `tests/test_security.py:1-844`
- Live environment & behavioral verification executed in this session:
  - `python --version` (`Python 3.13.5`), `fastapi 0.168.2`, `httpx 0.28.1`, `starlette 1.10.0`, `pydantic 2.13.4`, `uvicorn 0.58.0`, `sqlite3 3.49.1`
  - `python -m unittest discover -s tests -v` (`Ran 40 tests in 57.574s - OK`)
  - Empirical `TestClient` probes confirming `stream_async()` `0.032s` disconnect cleanup, `loop.call_soon_threadsafe` cross-thread filtering, `BackgroundTasks` lifecycle, and `TestClient.close()` vs `lifespan` behavior.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - all libraries and exact versions verified installed and tested in this session.
- Architecture: HIGH - all affected modules, schemas, locks, and route handlers inspected directly.
- Pitfalls: HIGH - existing test assertions (`200` vs `202`, `static/app.js`, sync `EventBus`, `TestClient.close()`) observed directly in code and test runs.

**Research date:** 2026-12-18
**Valid until:** 2027-01-17 (30 days; stable local Python/FastAPI/SQLite stack)
