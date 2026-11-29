# Google ADK 2.13 Engineering Playbook (ADK Referent Kit)

This playbook codifies the architecture, guardrails, testing, and operations standards for building enterprise agents with **Google Agent Development Kit (ADK 2.13)** on **Google Cloud Platform**. Every pattern links to a verified working implementation in this repository.

---

## 1. Agent Anatomy
- **`Agent` / `LlmAgent`**: model + system instruction + typed tools + lifecycle callbacks (`beauty_advisor/agent.py`).
- **`App`**: wraps `root_agent` + platform-wide `plugins` (`GovernancePlugin`) + optional `ContextCacheConfig` (`copilot/agent.py`).
- **`Runner`**: executes turns against a **`BaseSessionService`** (`backend/engines.py`):
  - `InMemorySessionService` → unit tests only.
  - `SqliteSessionService` → single-process local dev.
  - `DatabaseSessionService` (Cloud SQL PostgreSQL + `asyncpg`) → multi-instance Cloud Run (`docs/ADR-003-sessions-and-ownership.md`).
  - `VertexAiSessionService` → Vertex AI Agent Engine deployments.
- **Composition**: Use a single agent when all tools share one domain and risk profile (`beauty_advisor/`). Use **`AgentTool`** (not nondeterministic `transfer_to_agent`) for multi-domain routing (`evals/FINDINGS.md` D1.4: ~2x faster, ~1/3 tool calls). Use **`SequentialAgent`** when separating tool-calling data collection from strict Pydantic `output_schema` formatting (`advisor/structured_quote.py`). Use **A2A** (`advisor/a2a.py`) across team or language boundaries (`docs/ADK_MULTI_LANGUAGE.md`).

---

## 2. Tool Contract Checklist (Mandatory Before Merge)
1. **Strict input/output schemas**: Explicit Python types + unambiguous docstrings (Gemini reads them as the JSON Schema). Validate bounds/enums in code before external calls (`advisor/analytics.py`, `advisor/appointments.py`).
2. **Identity from state, never from the LLM**: Read `user:id`, `user:store`, `user:contact` from `tool_context.state`. Never expose `customer_id` as an LLM parameter (`claims/tools.py`, `advisor/appointments.py`).
3. **Writes require HITL + Idempotency**: Wrap state-changing tools in `FunctionTool(func=..., require_confirmation=True)` and pass a deterministic `Idempotency-Key` (`sha256(session_id|slot_id)` or `claim_id`) so retries never double-book or double-refund.
4. **Transient-only retries + timeouts + circuit breaker**: Retry only `Timeout`, `ConnectError`, `429`, `502`, `503`, `504` with bounded exponential backoff. Never retry `400`, `401`, `403`, `404`, `409`. Retry `POST` writes **only if idempotent**. Put a `CircuitBreaker` (`advisor/resilience.py`) in front of downstream APIs so 5 consecutive `5xx` fast-fail (`error_type="circuit_open"`).
5. **Typed errors, never stack traces**: Return structured dicts (`{"status": "unavailable", "error_type": ..., "retryable": bool, "message": ...}`) so the model degrades gracefully.
6. **BFF vs. granular tools**: Collapse chatty multi-call flows (product + stock + delivery) into a thin BFF endpoint (`GET /bff/product-fulfillment/{sku}` — `evals/FINDINGS.md` W3: `-66.7%` tool calls, `-48%` local HTTP p50).
7. **OpenAPI & BigQuery safety**: Always pass an explicit read-only `tool_filter` to `OpenAPIToolset` (`advisor/openapi_tools.py`). For customer-facing BigQuery tools, use static allowlisted SQL templates + `ScalarQueryParameter` + `maximum_bytes_billed` + read-only IAM (`advisor/analytics.py`, `docs/ADR-004-bigquery-tools-and-memory.md`).

---

## 3. State Scopes vs. Access Control
| Prefix | Scope | Example | Security Reality |
|---|---|---|---|
| *(none)* | Current session | `skin_type` | Persisted in `sessions` table |
| `temp:` | Current invocation (turn) | `temp:kb_searches`, `temp:last_claim_id` | Ephemeral; resets on HITL resume! |
| `user:` | All sessions of `(app_name, user_id)` | `user:id`, `user:store` | **Storage scope, NOT access control** |
| `app:` | Global across all users of `app_name` | Feature flags / static config | Never store per-user data here |

**Rule**: `user:id` stops the *LLM* from fabricating an ID, but real anti-IDOR requires authenticating the HTTP caller (`backend/auth.py` → `401`/`403`) and checking resource ownership (`SessionOwnershipStore`, order/claim `owner_id`) in backend code.

---

## 4. Callbacks vs. Plugins
- **Agent Callbacks** (`before_model_callback`, `before_tool_callback`): owned by the agent author. Used for prompt-injection short-circuiting (`prepare_request`), earlier-turn tool-result compaction (`-40%` input tokens in `evals/FINDINGS.md`), removing exhausted tools (`drop_exhausted_tools`), and domain policy checks (`guardrail_before_tool`).
- **Platform Plugins** (`BasePlugin`, e.g. `copilot/governance.py` `GovernancePlugin`): owned by the platform team, attached to `App(plugins=[...])`, and propagated into nested `AgentTool(include_plugins=True)` runs. Enforce deny-by-default allowlists, per-user-turn call/write budgets, and corporate recipient allowlists **before** human confirmation is requested.

---

## 5. Evaluation, Observability, Cost & Events
- **Two-Tier Evaluation** (`docs/ADR-002.md`):
  1. **Offline CI Gate** (`uv run scripts/verify.py`): unit/integration tests + 7 deterministic offline ADK evals + `scripts/check_docs.py` — zero network, zero cost, exits non-zero on any regression.
  2. **On-Demand Live Eval**: real Vertex AI Gemini + Discovery Engine reranker + Vertex AI `EvalTask` LLM-as-a-judge rubrics (always report sample size `n`).
- **Cloud Run & OTel** (`infra/advisor.tf`, `docs/DEPLOY_RUNBOOK.md`):
  - Always set `cpu_idle = false` (`--no-cpu-throttling`) for SSE & OTel span export.
  - Always set `OTEL_TRACES_SAMPLER=always_on` (overrides Cloud Run's unsampled `traceparent`).
  - Always set `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=NO_CONTENT` (GDPR).
- **Honest Cost Accounting** (`backend/llmops.py`): Report `"unknown"` when token pricing is unconfigured — never `0.0`.
- **Event-Driven Freshness** (`advisor/events.py`, `docs/ADR-005-kafka-and-pubsub.md`): At-least-once consumers MUST deduplicate via `processed_events`, guard per-key ordering with monotonic versions, and route poison messages to `<topic>.dlq`.

---

## 6. Common Failure Modes Observed in This Repo (`evals/FINDINGS.md`)
1. **Retrieval loop (7–9 KB calls/turn)**: Soft `"budget_exhausted"` messages get ignored → **remove the tool declaration** in `before_model_callback` (`drop_exhausted_tools`).
2. **Write-budget TOCTOU race**: Model emits 2 `create_draft` calls in one response → **reserve the write slot in `before_tool_callback`**, release on failure.
3. **HITL resume resets `temp:` state**: Resuming an approval starts a new invocation → key turn budgets on the **last user text event ID** in session history (`_turn_id`).
4. **Prompt injection in user-generated reviews**: Cross-encoder ranked a poisoned review #1 → **physically exclude untrusted reviews from the advice index** (`reviews_public`).
5. **Silent missing traces on Cloud Run**: Unsampled `traceparent` header → `OTEL_TRACES_SAMPLER=always_on`.
6. **Stale SKU/catalog cache**: Refresh via idempotent Kafka/Pub/Sub consumer (`advisor/events.py`) instead of waiting for restarts.
