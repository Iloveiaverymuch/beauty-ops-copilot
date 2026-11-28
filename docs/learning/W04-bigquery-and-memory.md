# W4 — Safe BigQuery Analytics Tool & GDPR-Compliant Customer Memory

## Problem
Letting an LLM write raw SQL against BigQuery risks SQL injection, data exfiltration, and runaway scan bills. Separately, storing customer preferences across sessions without TTL retention and a hard-delete path violates GDPR data-minimization and right-to-erasure requirements.

## Mental Model (One Line)
Never expose raw SQL to a customer-facing LLM: use static allowlisted parameterized queries with `maximum_bytes_billed` + read-only IAM, and scope every cross-session memory record to `user:id` with a TTL and a hard-delete path.

## How It Fails
- **String-formatted SQL**: `f"WHERE skin_type = '{skin_type}'"` turns prompt injection into SQL injection.
- **No `maximum_bytes_billed`**: A single unpartitioned BigQuery scan over terabytes of clickstream data blows up the monthly GCP bill.
- **Over-privileged IAM**: Giving the runtime SA `roles/bigquery.admin` or access to raw/internal datasets breaks data-layer isolation.
- **Immortal memory**: Storing preferences with no `expires_at` and no hard-delete ("forget me") path fails GDPR compliance.

## How It Is Measured
- `tests/test_bigquery_and_memory.py` verifies:
  1. SQL injection payload in `skin_type` is rejected before BigQuery is called, and `QueryJobConfig` uses `ScalarQueryParameter` with `use_legacy_sql=False`.
  2. `maximum_bytes_billed` cap is passed on every query, and `bytes_limit_exceeded` errors return a clean structured dict.
  3. Cross-session memory persists per `user:id`, enforces the key allowlist, hides expired rows, isolates Customer A from Customer B, and hard-deletes everything on `forget_customer_memory`.

## Where It Lives in the Code
- Safe BigQuery tool: `advisor/analytics.py`
- Cross-session memory & GDPR deletion: `advisor/memory.py`
- Architecture decision: `docs/ADR-004-bigquery-tools-and-memory.md`
- Spec & tests: `docs/specs/SPEC-013-bigquery-safe-analytics-and-customer-memory.md`, `tests/test_bigquery_and_memory.py`
