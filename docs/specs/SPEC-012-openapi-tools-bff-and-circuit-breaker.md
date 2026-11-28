# SPEC-012: OpenAPI-Generated Tools, BFF Aggregator & Circuit Breaker (W3)

## 1. Problem Statement & Motivation
- **Context**: Retail stock/delivery API integration (`mock_api/stock_api.py`, `advisor/tools.py`, `advisor/openapi_tools.py`, `advisor/resilience.py`).
- **Root Cause / Limitation**:
  1. Hand-written HTTP wrappers drift from upstream OpenAPI schemas; we need OpenAPI-generated tools (`OpenAPIToolset`) with strict operation allowlisting.
  2. Answering combined product + stock + delivery queries currently requires 3 separate tool calls, increasing model round-trips, latency, and input tokens.
  3. `advisor/tools.py` retries `503`s on every turn with no circuit breaker (Reliability Backlog #2), hammering failing downstream APIs and burning retry latency on every request.
- **Evidence**: `docs/RELIABILITY_BACKLOG.md` Section 2 ("Circuit breaker pattern"); `advisor/tools.py:257-273`.

## 2. Current Behavior vs. Proposed Behavior
- **Current Behavior**: Granular `_api_get` calls with retries on 5xx/timeout, no circuit breaker, no OpenAPI toolset generation, and no BFF aggregator endpoint.
- **Proposed Behavior**:
  1. **OpenAPI Toolset (`advisor/openapi_tools.py`)**:
     - Exports the OpenAPI schema from `mock_api.stock_api.app` with explicit `operationId`s (`get_stores`, `get_stock`, `get_delivery`, `get_product_fulfillment`) and `servers: [{"url": base_url}]`.
     - Builds ADK 2.13.0 `OpenAPIToolset(spec_dict=..., tool_filter=READ_ONLY_OPERATIONS, tool_name_prefix="retail_", allow_private_network_access=True)`.
     - Strictly excludes `/admin/fault`, `/refunds`, and `/appointments/*` from generated tools.
  2. **Thin BFF Aggregator (`GET /bff/product-fulfillment/{sku}?store=...&postcode=...`)**:
     - Returns `{sku, product, stock, delivery}` in a single HTTP call.
     - Wrapped in `advisor/tools.py` as `get_product_fulfillment(sku, store, postcode)` (with circuit breaker + typed errors).
     - Measured comparison ("3 granular tools" vs "1 BFF tool", `n = 20` deterministic combinations) recorded in `evals/FINDINGS.md`.
  3. **Circuit Breaker & Typed Errors (`advisor/resilience.py`, wired in `advisor/tools.py`)**:
     - `CircuitBreaker(failure_threshold=5, recovery_timeout_s=30.0)`: `CLOSED` → `OPEN` (fast-fails with 0 HTTP attempts) → `HALF_OPEN` (probe closes on success, re-opens on failure).
     - Typed error payloads returned to the model: `{"status": "unavailable", "error_type": "circuit_open"|"timeout"|"upstream_5xx"|"upstream_4xx", "retryable": bool, "reason": str, "message": str}`.
     - Retries transient errors only (`429`, `5xx`, timeouts); `4xx` other than `429` never retry and never trip the circuit breaker.

## 3. Interfaces & Contracts
- **BFF Endpoint**: `GET /bff/product-fulfillment/{sku}?store=<store>&postcode=<5-digits>` → `200 {sku, product, stock, delivery}` or `404`.
- **CircuitBreaker (`advisor/resilience.py`)**: `allow_request() -> bool`, `record_success()`, `record_failure()`, `state -> Literal["closed", "open", "half_open"]`, `reset()`.
- **OpenAPI Factory (`advisor/openapi_tools.py`)**: `build_retail_openapi_toolset(base_url=..., httpx_client_factory=...) -> OpenAPIToolset`.

## 4. Failure Modes & Edge Cases
- Downstream returns 5 consecutive `503`s → breaker trips `OPEN`; call #6 returns `error_type="circuit_open"`, `retryable=False` with `0` HTTP calls.
- After `recovery_timeout_s` elapses → breaker enters `HALF_OPEN`; one probe call succeeds → breaker returns to `CLOSED`.
- `404` (unknown SKU/store) returns `error_type="upstream_4xx"`, `retryable=False`, executes 1 attempt only, and does **not** trip the circuit breaker.
- OpenAPI spec contains admin/write endpoints → `tool_filter` guarantees they are never exposed by `get_tools()`.

## 5. Verification & Acceptance Criteria
- [ ] `tests/test_openapi_bff_resilience.py` covers OpenAPI contract tests (allowlist + offline `RestApiTool` execution via `ASGITransport`), BFF endpoint & tool tests, and circuit breaker fault-injection tests.
- [ ] Measured comparison (3 granular tools vs 1 BFF tool, `n = 20`) logged in `evals/FINDINGS.md`.
- [ ] `uv run scripts/verify.py` passes (all pytest + 7/7 offline ADK evals + `scripts/check_docs.py`).
- [ ] `docs/PROJECT_HANDOVER.md` and `docs/learning/W03-openapi-bff-and-resilience.md` updated.

## 6. Rollback & Migration Plan
- Additive modules (`advisor/resilience.py`, `advisor/openapi_tools.py`) and additive BFF route; existing `check_availability` / `delivery_options` contracts remain backwards-compatible.
