# W3 — OpenAPI Tools, BFF Aggregator & Circuit Breaker

## Problem
Wrapping enterprise APIs one-by-one by hand drifts from OpenAPI contracts, forces the LLM into multiple sequential tool calls (product + stock + delivery = 3 round-trips), and without a circuit breaker, a downstream outage makes every user turn burn the full retry + timeout budget.

## Mental Model (One Line)
Generate read-only tools from OpenAPI with an explicit allowlist, collapse chatty multi-call flows into a thin BFF tool, and put a circuit breaker in front of downstream HTTP calls so outages fast-fail.

## How It Fails
- **Unfiltered `OpenAPIToolset`**: Exposing an entire OpenAPI spec hands `/admin/*` or unconfirmed write endpoints directly to the LLM.
- **Chatty granular tools**: 3 separate tool calls = extra LLM turns, higher latency, and bloated tool-result tokens in the prompt.
- **No circuit breaker**: When a stock API returns `503` or times out, every incoming user request waits through `retries × timeout` seconds and keeps hammering the failing service.
- **Tripping on `404`**: Treating client/business errors (`404 unknown SKU`) as outages trips the breaker and causes self-inflicted downtime for all users.

## How It Is Measured
- **OpenAPI contract tests** (`tests/test_openapi_bff_resilience.py`): verify `tool_filter` exposes only read-only operations and excludes `/admin/fault` and `/refunds`, and execute generated `RestApiTool` instances offline via `httpx.ASGITransport`.
- **Granular (3 calls) vs BFF (1 call) benchmark** (`evals/FINDINGS.md`, `n = 20`): compares tool-call count, JSON payload size / estimated tokens, and round-trip latency.
- **Fault-injection tests**: 5 consecutive `503`s trip the breaker `OPEN` → call #6 fast-fails with `0` HTTP calls (`error_type="circuit_open"`); `404` does not trip; after `recovery_timeout_s`, `HALF_OPEN` probe closes the breaker on success.

## Where It Lives in the Code
- Circuit breaker: `advisor/resilience.py`
- OpenAPI toolset factory: `advisor/openapi_tools.py`
- BFF endpoint: `mock_api/stock_api.py` (`GET /bff/product-fulfillment/{sku}`)
- Resilient client + BFF tool: `advisor/tools.py` (`_api_get`, `get_product_fulfillment`)
- Spec, benchmark & tests: `docs/specs/SPEC-012-openapi-tools-bff-and-circuit-breaker.md`, `evals/FINDINGS.md`, `tests/test_openapi_bff_resilience.py`
