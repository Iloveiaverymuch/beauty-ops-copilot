# SPEC-019: Real User Registration/Login & Enriched Auth, Appointments & LLMOps UI

## 1. Problem Statement & Motivation
- **Context**: User authentication (`backend/auth.py`, `backend/app.py`), session state seeding (`backend/engines.py`), SSE event rendering (`backend/ui_events.py`), and the interactive web UI (`backend/static/index.html`).
- **Root Cause / Limitation**:
  1. The web UI had no real user registration/login flow; users could not create accounts, sign in/out, or observe `401`/`403` and cross-user session isolation interactively.
  2. In-store appointment booking tools (`list_appointment_slots`, `book_advisor_appointment`) had no rich UI cards, and new sessions did not seed `user:store` / `user:contact` from the authenticated user's profile.
  3. Developers/reviewers had no live browser console to inspect LLMOps KPIs (p50/p95, honest `"unknown"` cost, SLO alerts), circuit breaker state, offline eval results, A2A discovery, or anonymized thumbs-down candidates.

## 2. Proposed Behavior
1. **Real Registration & Login (`backend/auth.py`, `backend/app.py`)**:
   - SQLite `users.db` (or in-memory when `SESSIONS=memory`) storing `user_id`, `email` (unique), `password_hash` (`hashlib.scrypt` + 16-byte random salt), `display_name`, `role`, `store`.
   - `POST /auth/register`: validates email, password `>= 8` chars, store allowlist; always assigns `role="customer"` (blocks self-escalation to `reviewer`); returns `409` on duplicate email; returns `{token, user}`.
   - `POST /auth/login`: verifies scrypt hash in constant time; returns `{token, user}` or `401`.
   - `GET /auth/me`: requires valid Bearer token; returns verified user profile + owned `threads`.
   - `SEED_DEMO_REVIEWER=1` (enabled in `run_demo.sh`) seeds one local reviewer (`ops@retail-group.com` / `OpsReview2026!`).
2. **Session Profile Seeding (`backend/engines.py`)**:
   - `_ensure_session` seeds `user:id`, `user:store`, and `user:contact` from the authenticated user's stored profile.
3. **Appointment Cards & 3rd Tab Dev/LLMOps Console (`backend/ui_events.py`, `backend/app.py`, `backend/static/index.html`)**:
   - `GET /ops/summary` (requires `require_reviewer` → `401` anonymous, `403` customer, `200` reviewer) returns live `kpis`, `alerts`, `session_mode`, `circuit_breaker`, `last_eval`, `a2a_agent_id`, and `anonymized_feedback_candidates`.
   - Web UI adds: Sign-In / Sign-Up modal, header auth/session bar (`localStorage` token + logout), clickable appointment slot chips & booking confirmation card, and `🛠️ Dev & LLMOps Console` tab with 1-click A2A test.

## 3. Verification & Acceptance Criteria
- [ ] `tests/test_auth_and_ops_ui.py` verifies registration, anti-privilege-escalation, duplicate email `409`, login `200`/`401`, `/auth/me`, cross-user `403` session isolation, `/ops/summary` RBAC (`401`/`403`/`200`), and appointment UI event mapping.
- [ ] `uv run scripts/verify.py` passes offline with zero network egress.
