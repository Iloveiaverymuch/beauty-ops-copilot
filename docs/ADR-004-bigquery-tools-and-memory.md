# ADR-004: Safe BigQuery Tooling & Cross-Session Customer Memory

Status: accepted · Date: 2026-11-28 · Spec: `docs/specs/SPEC-013-bigquery-safe-analytics-and-customer-memory.md`

Each decision: context → decision → alternatives compared → consequences / when to revisit.

---

## 1. BigQuery Integration Strategy for Customer-Facing Agents

- **Context.** Customer-facing e-commerce assistants need bounded analytics (e.g., *"top-selling products for sensitive skin this month"*). Giving an LLM arbitrary SQL generation (`execute_sql`) on a customer-facing agent creates SQL injection, prompt-injection data exfiltration, and unbounded BigQuery scan-cost risks.
- **Decision.** For **B2C customer-facing tools**, use **allowlisted, parameterized Python tools** (`advisor/analytics.py`) with static SQL templates, closed enum validation, `ScalarQueryParameter` bindings, `maximum_bytes_billed` hard caps (10 MB default), row limits (`<= 20`), and a dedicated read-only service account (`roles/bigquery.jobUser` + dataset-level `roles/bigquery.dataViewer` on public views/tables only).
- **Comparison Matrix:**

| Option | Security & Injection Surface | Cost Control | Operational Fit | Best Use Case |
|---|---|---|---|---|
| **Custom Allowlisted Parameterized Tool (`advisor/analytics.py`)** | Minimal — static SQL template + closed input enum + bind parameters; zero free-form SQL | Explicit `maximum_bytes_billed` + `LIMIT` in code | Simple Python + `google-cloud-bigquery`; easy offline unit testing | **B2C customer-facing agents** with fixed analytical questions |
| **ADK 2.13.0 `BigQueryToolset` (`google.adk.integrations.bigquery`)** | Broader — supports schema inspection & dynamic SQL (`WriteMode.BLOCKED` recommended) | Relies on BQ quotas/project caps + tool config | Native ADK integration; zero boilerplate for ad-hoc exploration | **Internal B2B analyst copilots** behind SSO/IAP |
| **MCP Toolbox for Databases (`ToolboxToolset`)** | Strong — DBA-authored YAML parameterized queries exposed over MCP | Enforced per-query in Toolbox server + DB IAM | Separate managed Go service (Cloud Run); multi-DB (PG, AlloyDB, BQ, Spanner) | **Multi-team enterprise platforms** sharing governed DB tools across Python/Java/Go/TS agents |

- **Consequences.** B2C queries are deterministic, cost-capped, and immune to SQL injection. Adding a new B2C analytics question requires adding a reviewed SQL template (intentional governance gate).
- **When to Revisit.** When multiple teams (different languages) need to share the same governed BigQuery/Cloud SQL queries, migrate the templates into **MCP Toolbox for Databases** (`ToolboxToolset`).

---

## 2. Long-Term Cross-Session Customer Memory & GDPR Erasure

- **Context.** ADK session state (`user:` prefix) is great for structured session attributes, but long-term customer preferences (skin type, allergies, preferred store) require explicit retention policies (TTL) and a verifiable GDPR right-to-erasure ("forget me") deletion path.
- **Decision.**
  - Provide a dedicated preference store (`advisor/memory.py`: `CustomerMemoryStore` backed by SQLite locally / Cloud SQL in Cloud Run deployments) with a **closed preference-key allowlist**, explicit **`expires_at` TTL** (`MEMORY_RETENTION_DAYS = 90`), strict `user:id` scoping from `tool_context.state`, and a hard-delete `forget_customer_memory` tool.
  - Wire `build_memory_service()` to ADK 2.13.0's `InMemoryMemoryService` (offline/tests) or `VertexAiMemoryBankService` (managed semantic memory on Agent Engine, which also exposes `delete_memory`).
- **Consequences.** Customer preferences persist across sessions, expire automatically, remain strictly isolated per `user:id`, and can be hard-deleted on demand for GDPR compliance.
