# Google ADK in Polyglot Teams: Python, TypeScript, Java & Go (W8)

## 1. Official SDK Landscape
Google Agent Development Kit (ADK) is no longer Python-only: Google maintains official ADK SDKs for **Python**, **Java**, **Go**, and **TypeScript**. In a large retail organization with *"no language dogma"*, backend squads can stay in their primary stack while keeping a unified architecture.

| Language | Official ADK SDK | Typical Enterprise Squad Fit | Ecosystem Notes |
|---|---|---|---|
| **Python** | `google-adk` (reference SDK, fastest feature cadence) | AI/ML, Data Science, rapid prototyping, RAG & Vertex AI Eval | Richest eval & plugin ecosystem (`google.adk.evaluation`, `VertexAiMemoryBankService`, `BigQueryToolset`) |
| **TypeScript** | `@google/adk` | Front-end / BFF / Node.js e-commerce teams | Shares DTOs/Zod schemas directly with web BFFs; great fit for thin API aggregators |
| **Java** | `google-adk` (Maven / Spring Boot friendly) | Core retail backend, ERP/OMS, JVM microservices | Strong typing, Resilience4j circuit breakers, enterprise Spring Security / OIDC integration |
| **Go** | `google.golang.org/adk` | High-concurrency platform services, gateways, Kafka workers | Small container images, fast Cloud Run cold starts, native goroutine concurrency |

## 2. What Stays 100% Identical Across Languages
The architecture boundaries are **protocol- and platform-driven**, not Python-specific:
- **Inter-agent communication**: **A2A** (`/.well-known/agent.json` + JSON-RPC 2.0 `tasks/send`) — a Java or TypeScript copilot calls a Python advisor with zero shared code.
- **Tool servers**: **MCP** (Model Context Protocol) and **OpenAPI 3.x** specs — write a tool server once (e.g. Go MCP Toolbox for Databases or Java BFF) and consume it from any ADK language.
- **Persistence & Messaging**: **Cloud SQL PostgreSQL** (sessions), **BigQuery** (analytics & LLMOps KPIs), **Kafka / Cloud Pub/Sub** (idempotent event streams + DLQ).
- **Observability & Runtime**: **OpenTelemetry** (`OTEL_TRACES_SAMPLER=always_on`, `NO_CONTENT`) on **Cloud Run** (`cpu_idle = false`) + **Secret Manager** + **Model Armor**.

## 3. What Changes for a Non-Python Team
1. **Feature lag**: New ADK features (e.g. `ContextCacheConfig`, `Workflow`, native eval runners) usually land in Python first and follow in Java/Go/TS. Check the exact SDK release notes before committing to a preview API.
2. **Evaluation harness**: Even if an agent runs in Java/Go/TS, teams often run **Vertex AI Gen AI Evaluation** (`EvalTask`) or black-box HTTP `/chat/sync` evals in Python CI because evaluation is decoupled behind the HTTP/A2A contract.
3. **Structured schemas**: Replace Pydantic `BaseModel` with Zod (TypeScript), Jackson/Records (Java), or struct tags + JSON Schema (Go) — the discipline (strict typed tool contracts, identity from auth context, idempotency keys) is identical.
