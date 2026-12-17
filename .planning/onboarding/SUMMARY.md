# Onboarding Summary

**Onboarded:** 2026-12-17
**Repository:** `Enterprise Customer Support Chatbot` (ResolveAI)
**Objective:** Transform the project into an API-based platform (`FastAPI` + `/api/v1` + API Key/RBAC + decoupled optional UI)

## Codebase Map Created (`.planning/codebase/`)

- `STACK.md` — Python 3.13.5, Flask 3.1.1 (to be replaced with FastAPI), scikit-learn 1.9.0, PyTorch 2.14.0, SQLite 3, optional `google-genai`.
- `INTEGRATIONS.md` — Current `/api/*` routes, SSE `/api/stream`, Gemini adapter, local artifacts/DB.
- `ARCHITECTURE.md` — End-to-end message pipeline (`PII Guard -> Language -> Intent -> RAG -> Sentiment -> Confidence -> Workflow / Handoff -> SSE`).
- `STRUCTURE.md` — Directory layout (`app.py`, `config.py`, `db/`, `ml/`, `services/`, `training/`, `data/`, `templates/`, `static/`, `tests/`).
- `CONVENTIONS.md` — Typing, dataclass settings, service constructor DI, JSON patterns.
- `TESTING.md` — 9 `unittest` integration/unit tests in `tests/test_chatbot.py` (currently passing in ~3.75s), plus identified gaps.
- `CONCERNS.md` — Monolithic Flask/UI coupling, zero auth/RBAC, conversation IDOR, unredacted PII in downstream scorers/replies, hardcoded seed data, non-atomic DB writes, and single-process `EventBus`.

## Planning Artifacts Initialized (`.planning/`)

- `config.json` — GSD workflow configuration.
- `PROJECT.md` — Vision, brownfield baseline, locked architectural decisions, and success criteria.
- `REQUIREMENTS.md` — 19 scoped requirements across `API-*`, `SEC-*`, `DATA-*`, `RT-*`, `UI-*`, and `TEST-*`.
- `ROADMAP.md` — 5-phase execution roadmap for Milestone 1.
- `STATE.md` — Initialized at Phase 1 (ready to plan).

## Recommended Next Command

- `/gsd-plan-phase 1` — Generate the executable plan for **Phase 1: FastAPI Foundation, Versioned Routers & Contracts** (or `/gsd-discuss-phase 1` if you want to refine Phase 1 schema/routing details first).
