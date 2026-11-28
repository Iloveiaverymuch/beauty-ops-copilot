# ADR-006: Runtime Platform — Cloud Run vs. Vertex AI Agent Engine

Status: accepted · Date: 2026-11-28 · Spec: `docs/specs/SPEC-015-gcp-cloud-run-deployment-and-adr.md`

Each decision: context → decision → alternatives compared → consequences / when to revisit.

---

## 1. Context
Our dual-agent backend (`FastAPI + SSE + ADK 2.13.0`) must run on GCP with multi-instance scaling, persistent sessions, GDPR data residency (`europe-west1` / `eu`), custom auth middleware (`backend/auth.py`), and integration into existing enterprise microservices (BFFs, Kafka, BigQuery, Cloud SQL).

## 2. Decision
Deploy the conversational API on **Google Cloud Run v2** (`infra/advisor.tf`) paired with **Cloud SQL PostgreSQL** (`DatabaseSessionService`), **Secret Manager**, and **`cpu_idle = false`** (`--no-cpu-throttling`), while documenting when **Vertex AI Agent Engine** is the better fit.

## 3. Comparison Matrix: Cloud Run vs. Vertex AI Agent Engine

| Dimension | Google Cloud Run v2 (`infra/advisor.tf`) | Vertex AI Agent Engine |
|---|---|---|
| **Control & Middleware** | Full HTTP/FastAPI control: custom SSE frames, Model Armor edge filter, signed-token/IAP RBAC, BFF endpoints, PDF generation | Managed agent RPC surface (`stream_query`); less control over custom HTTP/BFF routes and middleware |
| **Sessions & Memory** | Explicit `DatabaseSessionService` (Cloud SQL PostgreSQL) — full SQL/GDPR deletion control, low lock-in | Native `VertexAiSessionService` + `VertexAiMemoryBankService` — zero DB ops |
| **Scaling & SSE** | Autoscaling with `min_instance_count = 1` (eliminates 4–8s ADK cold start) + `cpu_idle = false` for SSE & OTel flush | Fully managed scaling; no container sizing or `cpu_idle` tuning required |
| **Multi-Language Teams** | Language-agnostic container (Python, TypeScript, Java, Go) — fits polyglot enterprise squads | Primarily Python ADK / LangGraph deployment templates |
| **Observability** | Explicit OTel setup (`OTEL_TRACES_SAMPLER=always_on` required to override Cloud Run's unsampled `traceparent`) + Cloud Logging | Native Vertex AI trace & evaluation integration out of the box |
| **Cost Model** | Pay per vCPU-second + memory + Cloud SQL instance (predictable, transparent) | Managed Agent Engine compute + session/memory API billing |

## 4. Consequences & When to Revisit
- **Consequences**: Cloud Run gives full architectural alignment with enterprise e-commerce APIs (BFF, Kafka, Cloud SQL, IAP/API Gateway, polyglot teams), at the cost of owning container builds, `cpu_idle = false`, `OTEL_TRACES_SAMPLER=always_on`, and Cloud SQL sizing.
- **When to Revisit**: For pure-Python internal agents that need rapid zero-ops deployment and native `VertexAiMemoryBankService` without custom HTTP/BFF routes, deploy directly to **Vertex AI Agent Engine**.
