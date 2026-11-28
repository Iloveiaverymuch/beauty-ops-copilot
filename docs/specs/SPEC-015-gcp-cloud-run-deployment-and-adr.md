# SPEC-015: GCP Cloud Run Deployment Plan, Secret Manager & Platform ADR (W6)

## 1. Problem Statement & Motivation
- **Context**: GCP infrastructure-as-code (`infra/advisor.tf`), deployment runbook (`docs/DEPLOY_RUNBOOK.md`), and runtime architecture decision (`docs/ADR-006-cloud-run-vs-agent-engine.md`).
- **Root Cause / Limitation**: Existing `infra/run.tf` targets only the original `copilot`/`m365-mcp` pair and lacks the `advisor-api` Cloud Run v2 service, Cloud SQL PostgreSQL session store, Secret Manager bindings, `--no-cpu-throttling` (`cpu_idle = false`) for SSE streaming, and `OTEL_TRACES_SAMPLER=always_on`.

## 2. Current Behavior vs. Proposed Behavior
- **Current Behavior**: No Terraform definition for `advisor-api` + Cloud SQL + Secret Manager; no deploy runbook or Cloud Run vs Agent Engine ADR.
- **Proposed Behavior**:
  1. **`infra/advisor.tf` (plan-only, never applied without explicit approval)**:
     - Dedicated least-privilege service account (`advisor-sa`) with `roles/aiplatform.user`, `roles/cloudsql.client`, `roles/secretmanager.secretAccessor`, `roles/cloudtrace.agent`, `roles/logging.logWriter`, `roles/bigquery.jobUser` (zero `roles/owner` or `roles/editor`).
     - Cloud SQL PostgreSQL 16 instance (`google_sql_database_instance`) + `adk_sessions` database for `DatabaseSessionService`.
     - Secret Manager resources (`advisor-auth-secret`, `advisor-database-url`) mounted via `value_source.secret_key_ref` (zero plaintext secrets in HCL).
     - Cloud Run v2 service (`advisor-api`) with `cpu_idle = false` (`--no-cpu-throttling` for SSE + OTel batch flush), `OTEL_TRACES_SAMPLER = "always_on"`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT = "NO_CONTENT"`, `SESSIONS = "database"`, `min_instance_count = 1`, and Cloud SQL volume mount.
  2. **`docs/DEPLOY_RUNBOOK.md`**: step-by-step plan-only Terraform workflow, Secret Manager version population, Cloud SQL Auth Proxy local debugging, smoke tests, and rollback procedure.
  3. **`docs/ADR-006-cloud-run-vs-agent-engine.md`**: compares Cloud Run vs Vertex AI Agent Engine across control, cost, sessions, scaling, observability, and multi-language teams.
  4. **`tests/test_infra_invariants.py`**: static offline tests asserting all security, SSE, telemetry, and least-privilege invariants in `infra/advisor.tf`.

## 3. Verification & Acceptance Criteria
- [ ] `tests/test_infra_invariants.py` verifies `cpu_idle = false`, `OTEL_TRACES_SAMPLER = "always_on"`, `NO_CONTENT`, Secret Manager refs, Cloud SQL PostgreSQL 16, and least-privilege IAM (no `owner`/`editor`).
- [ ] `docs/ADR-006-cloud-run-vs-agent-engine.md` and `docs/DEPLOY_RUNBOOK.md` written and self-contained.
- [ ] Zero cloud resources created or mutated (`terraform apply` NOT executed).
- [ ] `uv run scripts/verify.py` passes + `docs/PROJECT_HANDOVER.md` + `docs/learning/W06-cloud-run-and-agent-engine.md` updated.

## 4. Rollback & Migration Plan
- Purely additive Terraform file (`infra/advisor.tf`) and documentation; zero impact on existing runtime or deployed services.
