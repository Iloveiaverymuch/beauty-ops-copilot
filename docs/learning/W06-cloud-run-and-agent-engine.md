# W6 — GCP Cloud Run Deployment & Cloud Run vs. Agent Engine

## Problem
Moving an ADK agent from laptop to Cloud Run breaks in three classic ways: (1) CPU throttling kills SSE streams and starves OpenTelemetry's `BatchSpanProcessor`, (2) Cloud Run's front-end sends unsampled `traceparent` headers so ADK's default `parentbased_always_on` drops every trace silently, and (3) plaintext secrets or over-privileged service accounts fail enterprise security review.

## Mental Model (One Line)
Deploy stateless ADK containers on Cloud Run with `cpu_idle = false`, `OTEL_TRACES_SAMPLER=always_on`, `NO_CONTENT`, Secret Manager refs, Cloud SQL sessions, and a dedicated least-privilege service account.

## How It Fails
- **Default CPU throttling (`cpu_idle = true`)**: Background OTel span flushing and long SSE streams stall or drop mid-turn.
- **Default OTel sampler**: Cloud Run injects `traceparent` with `sampled=0` → zero spans appear in Cloud Trace with zero error logs (D2.4 finding).
- **Scale-to-zero (`min_instance_count = 0`)**: First customer waits 4–8s for Python + ADK + Vertex SDK cold start.
- **Over-privileged SA (`roles/editor`)**: Breaks data-layer isolation and fails security audit.

## How It Is Measured
- `tests/test_infra_invariants.py` statically asserts every required invariant in `infra/advisor.tf` (`cpu_idle = false`, `OTEL_TRACES_SAMPLER = "always_on"`, `NO_CONTENT`, Secret Manager `secret_key_ref`, Cloud SQL PostgreSQL 16, least-privilege IAM).
- `terraform plan` verifies clean diff before any human-approved apply.

## Where It Lives in the Code
- Terraform stack (plan-only): `infra/advisor.tf`
- Deploy & rollback runbook: `docs/DEPLOY_RUNBOOK.md`
- Platform ADR: `docs/ADR-006-cloud-run-vs-agent-engine.md`
- Spec & invariant tests: `docs/specs/SPEC-015-gcp-cloud-run-deployment-and-adr.md`, `tests/test_infra_invariants.py`
