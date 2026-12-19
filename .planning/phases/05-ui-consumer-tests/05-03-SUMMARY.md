---
phase: 05-ui-consumer-tests
plan: 03
status: complete
subsystem: api-ui-and-domain-test-suite
tags: [unittest, testclient, ui-01, ui-02, test-01, workflows, multilingual, pii, llm-mock, validation]
requires:
  - 05-01
  - 05-02
provides:
  - Direct `create_app(..., serve_web_ui=False)` toggle tests (including `/static/app.js` `404 NOT_FOUND` & `/docs` `200`) and collection query filter tests (`?status=`, `?customer_id=`, `?industry=`) in `tests/test_api_v1.py`
  - Dedicated `UI-01` and `UI-02` consumer contract suite (`tests/test_ui_consumer.py`) verifying persisted threshold SSR across restart, `#apiKeyInput`/`#saveApiKeyBtn`/`#clearApiKeyBtn` without embedded `rai_*` secrets, headless `404`s, `static/app.js` `/api/v1/*` + `ReadableStream` SSE + `ErrorEnvelope` + `data.items` + `/api/v1/jobs/` polling, and `node --check static/app.js`
  - Comprehensive `TEST-01` gap-closure suite (`tests/test_domain_coverage.py`) covering `sim_activation`, `duplicate_charge_dispute`, `card_freeze_replacement`, `insurance_claim_status`, `legal_executive_escalation` + `WorkflowEngine` `resolved=False` fallback, `de`/`pt` end-to-end `/api/v1/chat`, plain 12-digit Aadhaar + `PIN/CVV` PII masking preserving INR `₹` amounts, mocked `google.genai.Client` + exception fallback in `ResponseAdapter`, and `422`/`404`/clamping edge cases
affects: []
tech-stack:
  added: []
  patterns: [isolated-tmp-dir-db-and-model, direct-factory-serve-web-ui-testing, sys-modules-genai-mocking, node-syntax-smoke-gate]
key-files:
  created:
    - tests/test_ui_consumer.py
    - tests/test_domain_coverage.py
  modified:
    - tests/test_api_v1.py
decisions:
  - "Replaced patch.object(SETTINGS, 'serve_web_ui', False) in tests/test_api_v1.py with direct create_app(..., serve_web_ui=False) instantiation and verified both GET / and GET /static/app.js return 404 NOT_FOUND while /api/v1/health and /docs stay 200."
  - "Isolated every create_app(...) call in tests/test_ui_consumer.py and tests/test_domain_coverage.py with temporary db_path and model_path under self.tmp_dir so retraining and state mutations never touch repo artifacts."
  - "Injected a fake google.genai.Client module via unittest.mock.patch.dict(sys.modules, ...) to verify ResponseAdapter external LLM activation and local NLG exception fallback without requiring live Gemini credentials or extra packages."
actuals:
  tokens: 6893
  tasks: 3
  commits: 2
  plan_head_before: 1f7b35767e7378cad2d6f2a7ac7836f0af8061fb
  plan_head_after: de56ecc792c686cfe6c700678ea8c585f9a149e0
metrics:
  completed_date: 2026-12-19
---

# Phase 5 Plan 03: UI Consumer & Comprehensive Domain Coverage Test Suite Summary

**Plan:** `05-03-PLAN.md` (Wave 3)
**Status:** Complete (`11/11` `test_api_v1` + `test_ui_consumer`, `5/5` `test_domain_coverage`, `57/57` full `unittest` suite passing with `0` failures/errors/skips)
**One-liner:** Completed `TEST-01` by adding direct `serve_web_ui=False` and collection query-filter tests to `tests/test_api_v1.py`, creating `tests/test_ui_consumer.py` (`UI-01`/`UI-02` SSR, headless, JS consumer, and `node --check` contracts), and creating `tests/test_domain_coverage.py` to close all remaining workflow, `de`/`pt` multilingual, PII, mocked Gemini LLM, and validation/clamping gaps.

## Delivered Artifacts

### Task 1: Headless UI Toggle, Query Filters & `UI-01`/`UI-02` Consumer Contracts (`tests/test_api_v1.py`, `tests/test_ui_consumer.py`)
- Updated `test_web_ui_toggle_and_sse_stream` in `tests/test_api_v1.py` to instantiate `create_app(..., serve_web_ui=False)` directly (removing `SETTINGS` monkeypatching), verifying `headless_app.state.serve_web_ui is False`, `GET /` and `GET /static/app.js` returning `404 NOT_FOUND` `ErrorEnvelope`, and `GET /api/v1/health` + `GET /docs` returning `200`. (`d201c85`)
- Added `test_collection_query_filters` in `tests/test_api_v1.py` verifying `GET /api/v1/handoffs?status=claimed|pending|resolved`, `GET /api/v1/proactive/alerts?customer_id=CUST-102`, `GET /api/v1/kb/docs?industry=telecom`, and `GET /api/v1/jobs?status=succeeded|queued`. (`d201c85`)
- Created `tests/test_ui_consumer.py` (`UIConsumerTests`) verifying persisted `system_settings.confidence_threshold` (`0.80`) rendering in `GET /` HTML across restart, `#apiKeyInput`/`#saveApiKeyBtn`/`#clearApiKeyBtn` presence with zero `rai_*` secrets and zero inline `on*=` attributes, `serve_web_ui=False` `404`/`200` routes, all migrated `/api/v1/*` routes, `localStorage` `"resolveai-api-key"`, `"X-API-Key"`, `ReadableStream` `getReader` SSE (and no `new EventSource`), `ErrorEnvelope` extraction, `data.items` unpacking, `/api/v1/jobs/` polling, `403` graceful fallbacks, and `node --check static/app.js`. (`d201c85`)

### Task 2: Remaining Workflows, `de`/`pt` Chat, PII & Mocked External LLM (`tests/test_domain_coverage.py`)
- Added `test_remaining_autonomous_workflows_and_fallback` verifying end-to-end `/api/v1/chat` for `sim_activation` (`CUST-201` -> `ESIM_PROVISIONED` & `LPA:1$esim.bharattel.in$`), `duplicate_charge_dispute` (`CUST-301` -> `TXN-8841` `PROVISIONAL_CREDIT_ISSUED` / `REVERSED_DUPLICATE`), `card_freeze_replacement` (`CUST-301` -> `CARD_FROZEN_REPLACED` / `replacement_last4 == "9104"`), `insurance_claim_status` (`CUST-301` -> `CLM-8821`), and `legal_executive_escalation` (`status == "escalated"`) plus direct `WorkflowEngine.execute()` returning `resolved=False` for `legal_executive_escalation` and unknown intents. (`de56ecc`)
- Added `test_german_and_portuguese_end_to_end_chat` verifying `detect_language` and `/api/v1/chat` localized autonomous replies for German (`de`) and Portuguese (`pt`). (`de56ecc`)
- Added `test_plain_aadhaar_and_pin_cvv_pii_masking` verifying `_AADHAAR_PLAIN_RE` (`AADHAAR` / `[AADHAAR-REDACTED]`) and `_SECRET_PIN_RE` (`PIN/CVV` / `[SECRET-REDACTED]` for `cvv`, `mpin`, `upi pin`) while preserving `₹2,50,000`. (`de56ecc`)
- Added `test_response_adapter_external_llm_and_fallback` mocking `google.genai.Client` (`use_external_llm=True`, `gemini_api_key="test-key"`) to verify `active_backend == f"fine_tuned_llm:{SETTINGS.fine_tuned_model_id}"`, refined LLM output, and clean fallback to local NLG on `RuntimeError`. (`de56ecc`)

### Task 3: Validation, 404 & Clamping Edge Cases + Full Suite Gate (`tests/test_domain_coverage.py`)
- Added `test_validation_clamping_and_not_found_edge_cases` verifying non-object JSON bodies (`["not", "an", "object"]`, `"scalar-string"`) -> `422 REQUEST_VALIDATION_ERROR`, unknown `customer_id`/`conversation_id`/`handoff_id` -> `404 ENTITY_NOT_FOUND`, blank `reply_text` -> `422 REQUEST_VALIDATION_ERROR`, `csat_score` clamping (`0->1`, `10->5`) with low-CSAT non-feedback branch (`feedback_recorded is None`), and `confidence_threshold` clamping `[0.30, 0.95]` (`0.10 -> 0.30`, `1.20 -> 0.95`) via `PATCH /api/v1/settings` and `POST /api/v1/settings/threshold`. (`de56ecc`)

## Deviations from Plan

### Environment / Tooling Notes
- Subagent sandbox blocked direct `.git/index.lock` writes during `git commit`, while Task 1 (`d201c85`) and Tasks 2–3 (`de56ecc`) were committed cleanly on `main`.

## Verification & Self-Check

- **Task 1 `<verify><automated>`:** `python -m unittest tests.test_api_v1 tests.test_ui_consumer -v` -> `Ran 11 tests in 12.736s` — `OK`.
- **Task 2 `<verify><automated>`:** `python -m unittest tests.test_domain_coverage -v` -> `Ran 4 tests in 3.511s` — `OK`.
- **Task 3 / Full Suite Gate:** `python -m unittest discover -s tests -v` -> `Ran 57 tests in 65.059s` — `OK` (`0` failures, `0` errors, `0` skips).
- **JS Syntax Check:** `node --check static/app.js` executed inside `test_ui02_static_js_v1_consumer_contracts_and_syntax` -> exit code `0`.

## Self-Check: PASSED
- Verified `tests/test_api_v1.py`, `tests/test_ui_consumer.py`, and `tests/test_domain_coverage.py` exist on disk and commits `d201c85` and `de56ecc` are ancestors of `HEAD` (`de56ecc`).
- Confirmed `git status --short` shows zero unintended modifications to `artifacts/models/intent_pipeline.joblib` or `support_chatbot.db`.
