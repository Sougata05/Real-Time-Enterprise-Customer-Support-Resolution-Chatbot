# Testing Patterns

**Analysis Date:** 2026-12-17

## Test Framework

**Runner:**
- Python standard library `unittest` (`unittest.TestCase`), verified on Python 3.13.5.
- Config: None (no `pytest.ini`, `pyproject.toml`, `tox.ini`, or `.coveragerc`; `.gitignore` lists `.pytest_cache/`, though `pytest` is not in `requirements.txt`).

**Assertion Library:**
- Built-in `unittest.TestCase` assertions (`assertEqual`, `assertIn`, `assertNotIn`, `assertTrue`, `assertFalse`, `assertIsNotNone`, `assertGreaterEqual`, `assertLess`).

**Run Commands:**
```powershell
python -m unittest discover -s tests -v    # Run full test suite (recommended, from README.md)
python tests/test_chatbot.py              # Run test module directly via unittest.main()
```
- Verified execution in workspace: `Ran 9 tests in 3.749s` (`OK`).

## Test File Organization

**Location:**
- Centralized in `tests/` (separate from application packages).

**Structure:**
```text
tests/
└── test_chatbot.py    # Single suite: EnterpriseSupportChatbotTests (9 test methods, 252 lines)
```

**Naming:**
- Test module: `test_<domain>.py` (`tests/test_chatbot.py`).
- Test methods: `test_<behavior_under_test>` describing end-to-end flows or module behaviors (`test_poor_grammar_and_personalization_autonomous_resolution`, `test_pii_masking_guardrail_and_persistence`).

## Test Structure

**Suite Organization (`tests/test_chatbot.py`):**
```python
class EnterpriseSupportChatbotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="support_test_"))
        self.db_path = self.tmp_dir / "test_support.db"
        self.app = create_app(db_path=str(self.db_path), confidence_threshold=0.65)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
```

**Patterns:**
- Instantiate the full Flask app via `create_app(db_path=..., confidence_threshold=0.65)` and exercise HTTP endpoints using `self.app.test_client()`.
- Combine integration assertions against HTTP JSON payloads (`res.get_json()`) with direct unit calls to pure helpers (`detect_language`, `analyze_sentiment`, `mask_pii`, `EventBus`) inside the same `TestCase`.
- Verify stateful multi-step workflows sequentially within a single test (e.g., `POST /api/chat` escalation -> `GET /api/handoffs` -> `POST /api/handoffs/<id>/claim` -> `POST /api/handoffs/<id>/reply`).

## Mocking & Isolation

**Mocking Framework:**
- None used (`unittest.mock` is absent). Tests exercise real `IntentClassifier`, `KnowledgeRetriever`, `ResolutionConfidenceScorer`, `WorkflowEngine`, `HandoffService`, and local `ResponseAdapter` (`use_external_llm` defaults to `False`).

**Database Isolation vs. Shared Filesystem Side Effects:**
- SQLite state is isolated per test via `tempfile.mkdtemp(prefix="support_test_")`.
- **Shared artifact side effect:** `create_app()` instantiates `IntentClassifier()` using default `MODEL_PATH = MODELS_DIR / "intent_pipeline.joblib"` (`ml/intent_model.py:21, 144`), and `SupportDatabase.seed_if_empty()` calls `export_training_artifacts()` writing to `DATA_DIR` (`db/database.py:161`). Running `test_survey_feedback_and_model_retraining_loop` calls `POST /api/model/retrain`, which overwrites the repo's `artifacts/models/intent_pipeline.joblib` on disk.

## Coverage & Test Types

**Coverage Tooling:**
- None configured (`coverage` / `pytest-cov` not present in `requirements.txt` or repo config).

**Existing Test Coverage (`tests/test_chatbot.py`, 9 tests):**
- **Autonomous resolution & personalization (`lines 32-52`):** Noisy grammar `order_tracking_delay` via `POST /api/chat`, INR `₹500.00` credit, VIP profile grounding, `trigger_survey`.
- **Sentiment & trajectory (`lines 53-77`):** Multi-turn `refund_return` anger detection (`empathetic_deescalation`) followed by positive message yielding `improving` trajectory.
- **Escalation & live handoff (`lines 78-122`):** `fraud_unauthorized_wire` escalation (`score < 0.65`), `/api/handoffs` queue context, `/claim`, and `/reply` with `resolve_ticket=True`.
- **Proactive outreach (`lines 123-153`):** `POST /api/proactive/scan` detecting `delayed_delivery`, `failed_payment`, `network_degradation`; localized Hindi (`hi`) and Bengali (`bn`) alerts; short `"retry"` reply resolving `payment_failed`.
- **Multilingual detection & response (`lines 154-169`):** `detect_language` + `POST /api/chat` for `es`, `fr`, `hi`, `bn`.
- **CSAT survey & closed-loop retraining (`lines 170-197`):** `POST /api/surveys` feedback capture and `POST /api/model/retrain`.
- **Sentiment unit check (`lines 198-202`):** `analyze_sentiment` caps/exclamation anger scoring.
- **PII guardrail (`lines 203-226`):** `mask_pii` for card number, PAN, grouped Aadhaar, OTP, non-redaction of `₹2,50,000`, and DB persistence redaction in `POST /api/chat`.
- **Settings, EventBus & demo reset (`lines 227-249`):** `POST /api/settings/threshold`, `EventBus` pub/sub queue delivery, `POST /api/demo/reset`, `GET /api/analytics`.

## Test Coverage Gaps

**Untested API Endpoints (`app.py`):**
- `GET /` (HTML template rendering), `GET /api/health`, `GET /api/customers`, `GET /api/customers/<customer_id>`, `GET /api/conversations/<conversation_id>`, `GET /api/proactive/alerts`, and query filtering (`GET /api/handoffs?status=...`, `GET /api/proactive/alerts?customer_id=...`).
- `GET /api/stream` (SSE endpoint) and `EventBus.stream()` keepalive/full-queue eviction (`services/event_bus.py:34-53`).
- Multi-turn messages sent to an already-`escalated` conversation (`services/chatbot_orchestrator.py:111-152`) and intermediate agent replies with `resolve_ticket=False` (`services/handoff_service.py:138-139`).

**Input Validation & Error Handling Gaps (`app.py`):**
- Zero negative tests for HTTP `400` or `404` paths across any endpoint:
  - `POST /api/chat`: missing/blank `customer_id` or `message` (`400`), unknown `customer_id` (`404`).
  - `POST /api/settings/threshold`: non-numeric input (`400`) and clamping bounds (`0.30..0.95`).
  - `POST /api/surveys`: missing `conversation_id` (`400`), non-integer `csat_score` (`400`), unknown `conversation_id` (`404`), `csat_score` clamping (`1..5`), `corrected_intent`, and low-CSAT non-feedback branch (`services/survey_feedback.py:49`).
  - `POST /api/handoffs/<id>/claim` and `/reply`: missing `reply_text` (`400`), unknown `handoff_id` (`404`).
  - Malformed or non-object JSON payloads (`request.get_json(silent=True) or {}` does not guard against JSON arrays/primitives calling `.get(...)`).

**Authentication & Authorization Coverage:**
- No auth, API token, session, or role-based access tests exist because `app.py` has no authentication or authorization layer protecting agent/admin endpoints (`/api/handoffs/*`, `/api/settings/threshold`, `/api/demo/reset`, `/api/model/retrain`, `/api/customers/*`).

**ML, Workflow & Integration Gaps:**
- **Workflow coverage:** 5 of 11 workflows in `services/workflow_engine.py` are untested end-to-end (`roaming_billing`, `sim_activation`, `duplicate_charge_dispute`, `card_freeze_replacement`, `insurance_claim_status`), plus `legal_executive_escalation` and the fallback `resolved=False` branch.
- **Language coverage:** German (`de`) and Portuguese (`pt`) in `ml/language.py` have no tests.
- **PII edge cases:** Plain 12-digit Aadhaar (`_AADHAAR_PLAIN_RE`) and `PIN/CVV` (`_SECRET_PIN_RE`) patterns in `ml/pii_guard.py` are untested.
- **External LLM path:** `ResponseAdapter` with `USE_EXTERNAL_LLM=true` / mocked `google.genai.Client` and exception fallback (`ml/llm_adapter.py:17-23, 60-77`) has no tests.
- **Training & DB edge cases:** `training/train_models.py` (`export_sft_dataset`, `train_pytorch_intent_head`) and duplicate proactive alert suppression (`db/database.py:586-591`) are untested.
- **Frontend:** `static/app.js` and `templates/index.html` have no automated JS or browser E2E tests.

---

*Testing analysis: 2026-12-17*
