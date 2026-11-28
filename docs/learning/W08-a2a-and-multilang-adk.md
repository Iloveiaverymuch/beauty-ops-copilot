# W8 — A2A Interoperability & Polyglot ADK Teams

## Problem
In an enterprise e-commerce organization, different teams build agents and services in different languages (Python, TypeScript, Java, Go). Sharing internal Python imports (`from beauty_advisor import ...`) couples teams and blocks polyglot adoption.

## Mental Model (One Line)
Use **A2A** (`/.well-known/agent.json` + authenticated JSON-RPC 2.0 `tasks/send`) at team/service boundaries so any agent can discover and invoke another agent's capabilities without sharing a language or runtime.

## How It Fails
- **Static card only**: Publishing a dataclass without real discovery or task endpoints is "paper A2A" — never tested over HTTP.
- **Unauthenticated A2A**: Exposing `/a2a/tasks/send` without Bearer/OIDC authentication allows arbitrary internal capability invocation.
- **A2A everywhere (over-engineering)**: Using A2A between two sub-agents in the same Python process adds HTTP latency for zero gain; use `AgentTool` in-process and A2A across service/team boundaries.

## How It Is Measured
- `tests/test_a2a_live_protocol.py` verifies `GET /.well-known/agent.json`, authenticated `call_lea_over_a2a("deterministic_quote_generation", ...)` end-to-end, `401` on unauthenticated calls, and clean failure on unadvertised capabilities.

## Where It Lives in the Code
- A2A card, dispatcher & client: `advisor/a2a.py`
- HTTP discovery & JSON-RPC endpoint: `backend/app.py` (`/.well-known/agent.json`, `/a2a/tasks/send`)
- Polyglot reference: `docs/ADK_MULTI_LANGUAGE.md`
- Spec & tests: `docs/specs/SPEC-017-a2a-interoperability-and-multilang-note.md`, `tests/test_a2a_live_protocol.py`
