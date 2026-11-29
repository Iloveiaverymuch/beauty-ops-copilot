# SPEC-017: Real A2A Interoperability & Multi-Language ADK Awareness (W8)

## 1. Problem Statement & Motivation
- **Context**: `advisor/a2a.py`, `backend/app.py`, and multi-language team enablement (`docs/ADK_MULTI_LANGUAGE.md`).
- **Root Cause / Limitation**: `advisor/a2a.py` only returned a static `AgentCard` dataclass with no HTTP discovery endpoint (`/.well-known/agent.json`), no JSON-RPC 2.0 `tasks/send` endpoint, and no A2A client allowing Operations Copilot (or a polyglot remote agent) to invoke Léa's capabilities.

## 2. Proposed Behavior
1. **A2A Server Endpoints (`backend/app.py`)**:
   - `GET /.well-known/agent.json`: serves Léa's A2A `AgentCard` JSON (`to_a2a_dict()`).
   - `POST /a2a/tasks/send` (protected by `require_authenticated`): validates JSON-RPC 2.0 `tasks/send` requests, dispatches allowlisted capabilities via `advisor.a2a.dispatch_a2a_task`, and returns a standardized A2A `Task` envelope (`id`, `status.state`, `artifacts`).
2. **A2A Client (`advisor/a2a.py` `call_lea_over_a2a`)**:
   - Fetches `/.well-known/agent.json`, verifies the requested capability is advertised on the remote `AgentCard`, and invokes `POST /a2a/tasks/send` with Bearer authentication.
3. **Multi-Language ADK Reference (`docs/ADK_MULTI_LANGUAGE.md`)**:
   - One-page engineering note covering Google ADK in Python, TypeScript, Java, and Go, what remains language-agnostic (A2A, MCP, OpenAPI, OTel, Cloud SQL, Cloud Run), and what changes for non-Python squads.

## 3. Verification & Acceptance Criteria
- [ ] `tests/test_a2a_live_protocol.py` verifies `/.well-known/agent.json`, authenticated end-to-end `call_lea_over_a2a` invoking `deterministic_quote_generation`, `401` on unauthenticated `POST /a2a/tasks/send`, and error handling for unknown capabilities.
- [ ] `docs/ADK_MULTI_LANGUAGE.md` written and self-contained.
- [ ] `uv run scripts/verify.py` passes + `docs/PROJECT_HANDOVER.md` + `docs/learning/W08-a2a-and-multilang-adk.md` updated.

## 4. Rollback & Migration Plan
- Additive endpoints and helper functions; existing `AgentCard` / `get_advisor_agent_card` / `to_a2a_dict` signatures remain 100% backwards-compatible.
