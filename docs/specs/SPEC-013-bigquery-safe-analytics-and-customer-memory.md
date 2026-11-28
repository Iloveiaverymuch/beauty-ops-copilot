# SPEC-013: Safe Read-Only BigQuery Analytics Tool & GDPR-Compliant Customer Memory (W4)

## 1. Problem Statement & Motivation
- **Context**: Retail analytics queries over BigQuery (`advisor/analytics.py`) and cross-session customer preference memory (`advisor/memory.py`).
- **Root Cause / Limitation**:
  1. Allowing an LLM to generate arbitrary SQL introduces SQL injection, unauthorized table access, and runaway BigQuery scan costs.
  2. Léa has no persistent cross-session customer preference store (skin type, allergies, preferred store) and no GDPR right-to-erasure ("forget me") deletion path.

## 2. Current Behavior vs. Proposed Behavior
- **Current Behavior**: No read-only BigQuery analytics tool and no cross-session customer memory service.
- **Proposed Behavior**:
  1. **Safe Read-Only BigQuery Tool (`advisor/analytics.py`)**:
     - `top_products_by_skin_type(skin_type, days=30, limit=5)`:
       - Static allowlisted SQL template only (zero string interpolation of user inputs).
       - Closed allowlist for `skin_type` (`dry`, `oily`, `sensitive`, `combination`, `normal`); bounded `days` (`1..90`) and `limit` (`1..20`).
       - `google.cloud.bigquery.QueryJobConfig` with `ScalarQueryParameter`, `maximum_bytes_billed` cap (default 10 MB), `use_legacy_sql=False`, and explicit query timeout.
       - Least-privilege read-only IAM requirement (`roles/bigquery.jobUser` + dataset-level `roles/bigquery.dataViewer` on public tables only).
  2. **Long-Term Customer Memory (`advisor/memory.py`)**:
     - `CustomerMemoryStore` (SQLite locally) + `build_memory_service()` (`InMemoryMemoryService` / `VertexAiMemoryBankService` in ADK 2.13.0).
     - ADK tools reading `user:id` exclusively from `tool_context.state`:
       - `save_customer_preference(key, value, tool_context)` (closed key allowlist, explicit `expires_at` TTL via `MEMORY_RETENTION_DAYS=90`).
       - `get_customer_preferences(tool_context)` (returns non-expired preferences for `user:id` only).
       - `forget_customer_memory(tool_context)` (GDPR hard delete of all rows for `user:id`).
  3. **ADR**: `docs/ADR-004-bigquery-tools-and-memory.md` comparing custom allowlisted tools vs ADK `BigQueryToolset` vs MCP Toolbox for Databases, and local memory vs `VertexAiMemoryBankService`.

## 3. Interfaces & Contracts
- **Analytics**: `top_products_by_skin_type(skin_type: str, days: int = 30, limit: int = 5) -> dict` returning `{"status": "ok", "skin_type", "days", "items": [...], "bytes_billed_cap": int}` or typed error (`invalid_parameter`, `bytes_limit_exceeded`, `upstream_error`).
- **Memory**: `save_customer_preference(key, value)`, `get_customer_preferences()`, `forget_customer_memory()` — identity always injected from `tool_context.state["user:id"]`.

## 4. Failure Modes & Edge Cases
- SQL injection string in `skin_type` → rejected by allowlist before BigQuery is invoked; SQL uses `@skin_type` bind parameter.
- BigQuery scan exceeding `maximum_bytes_billed` → caught and returned as `{"status": "error", "error_type": "bytes_limit_exceeded"}`.
- Expired preferences (`expires_at < now`) → excluded from reads.
- Cross-customer access → `user:id` isolation guarantees Customer B cannot read or delete Customer A's memory.
- GDPR erasure → hard-deletes all preferences for `user:id`; subsequent reads return empty.

## 5. Verification & Acceptance Criteria
- [ ] `tests/test_bigquery_and_memory.py` verifies SQL injection rejection, parameterized query + `maximum_bytes_billed` cap, `bytes_limit_exceeded` handling, bounds validation, cross-session memory, TTL expiry, cross-customer isolation, and GDPR hard deletion.
- [ ] `docs/ADR-004-bigquery-tools-and-memory.md` written and self-contained.
- [ ] `uv run scripts/verify.py` passes offline with zero cloud calls.
- [ ] `docs/PROJECT_HANDOVER.md` and `docs/learning/W04-bigquery-and-memory.md` updated.

## 6. Rollback & Migration Plan
- Purely additive modules (`advisor/analytics.py`, `advisor/memory.py`) with zero breaking changes to existing tools or schemas.
