---
name: add-adk-tool
description: Checklist and scaffold for adding a safe, deterministic Google ADK 2.13 tool with strict schema, state-injected identity, idempotency, transient-only retries, HITL, and offline tests.
---

# Add ADK Tool Skill

Use this skill whenever adding a new tool to an ADK agent.

## Mandatory Checklist
1. **Schema & Bounds**:
   - Explicit Python type hints and clear docstring (Gemini reads this as the JSON Schema).
   - Validate enums, regexes, and numeric bounds before making external calls; return typed error dicts, never raise unhandled exceptions.
2. **Identity & Anti-IDOR**:
   - Read `user:id`, `user:store`, `user:contact` strictly from `tool_context.state` — NEVER accept them as LLM parameters.
   - Store ephemeral turn references under `temp:`.
3. **Write Safety (if state-changing)**:
   - Wrap in `FunctionTool(func=..., require_confirmation=True)`.
   - Send a deterministic `Idempotency-Key` derived from `(session_id, target_id)` or `claim_id`.
4. **Network Resilience**:
   - Bounded timeout + bounded exponential backoff on **transient errors only** (`Timeout`, `ConnectError`, `429`, `502`, `503`, `504`).
   - Never retry `400`, `401`, `403`, `404`, `409`.
   - Protect downstream APIs with `CircuitBreaker` (`advisor/resilience.py`).
5. **Regression Tests & Audit**:
   - Add offline tests covering happy path, invalid input, duplicate call idempotency, HITL refuse vs approve, and non-transient `4xx` no-retry.
   - Run `review-adk-tool` audit table and `uv run scripts/verify.py`.
