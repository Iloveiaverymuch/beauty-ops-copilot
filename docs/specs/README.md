# Spécifications Techniques & Règles de Non-Régression

Ce répertoire regroupe les spécifications canoniques de l'ensemble des sous-systèmes de **Beauty Ops Copilot**. Chaque spécification décrit en détail :
1. Le **fonctionnement métier et technique** du composant.
2. Les **interfaces et contrats** (schémas Pydantic, signatures d'outils, formats d'événements SSE).
3. Les **tests à passer** (tests unitaires pytest et cas d'évaluation ADK bloquants).
4. Les **risques de régression** et les mécanismes de mitigation en code.

---

### Cartographie des Spécifications

| N° | Spécification | Périmètre Composant | Fichiers Clés | Tests Associés |
| :--- | :--- | :--- | :--- | :--- |
| **SPEC-001** | [Claims HITL Lock & State Safety](SPEC-001-claims-hitl-lock-and-state-safety.md) | Validation `/chat/confirm`, verrous et reprise | `backend/app.py` | `test_confirm_request_validation` |
| **SPEC-002** | [Léa B2C & RAG Agentique](SPEC-002-b2c-beauty-advisor-and-agentic-rag.md) | RAG hybride, budgets d'outils, citations, compaction | `beauty_advisor/agent.py`, `advisor/tools.py` | `test_cards_come_from_tool_results_not_from_text`, évals ADK |
| **SPEC-003** | [Devis Déterministe & SequentialAgent](SPEC-003-deterministic-quotes-and-sequential-agent.md) | Pipeline en 2 étapes, `output_schema`, PDF print-ready | `advisor/structured_quote.py` | `test_sequential_agent_pipeline_separation`, `test_devis_pdf_generation` |
| **SPEC-004** | [Moteur de Réclamations & Idempotence](SPEC-004-claims-engine-policy-triage-and-idempotency.md) | Machine à états SQLite, remboursements idempotents | `advisor/claims.py`, `claims/tools.py` | `test_idempotent_refund_execution`, `test_claims_workflow_state_machine_transition` |
| **SPEC-005** | [Copilot Opérations & MCP Workspace](SPEC-005-operations-copilot-and-workspace-mcp.md) | Routeur multi-agents, outils MCP, GovernancePlugin | `copilot/agent.py`, `workspace_mcp/server.py` | `test_governance_blocks_external_exfiltration`, `test_call_budget_limits_tool_recursion` |
| **SPEC-006** | [Sécurité en Profondeur & Model Armor](SPEC-006-defense-in-depth-guardrails-and-model-armor.md) | Scan périmètre, short-circuiting <10ms, scoped states | `guardrails/model_armor.py`, `beauty_advisor/agent.py` | `test_model_armor_blocks_prompt_injection`, évals canaris |
| **SPEC-007** | [Suite d'Évaluation & Pipeline CI/CD](SPEC-007-evaluation-suite-and-verification-pipeline.md) | Two-tier eval, script canonique `scripts/verify.py` | `evals/adk/`, `evals/vertex/`, `scripts/verify.py` | `uv run scripts/verify.py` (193 tests, 7/7 évals, `check_docs.py`) |
| **SPEC-008** | [API FastAPI, Streaming SSE & Concurrence](SPEC-008-backend-api-sse-streaming-and-concurrency.md) | Passerelle SSE, verrous de thread, mode `/chat/sync` | `backend/app.py`, `backend/engines.py` | `test_chat_stream_contract_with_a_fake_engine`, `test_sync_chat_buffers_one_turn` |
| **SPEC-009** | [Business-Card Cleanup & Docs Consistency (W0)](SPEC-009-business-card-cleanup-and-docs-consistency.md) | Neutralisation, honnêteté des métriques, gate `check_docs.py` | `scripts/check_docs.py`, `scripts/verify.py`, `README.md` | `tests/test_docs_consistency.py`, `uv run scripts/verify.py` |
| **SPEC-010** | [Persistent Sessions, Multi-Instance & Ownership (W1)](SPEC-010-persistent-sessions-multi-instance-and-ownership.md) | `DatabaseSessionService`, multi-instance, auth & RBAC, anti-IDOR | `backend/engines.py`, `backend/auth.py`, `backend/app.py`, `advisor/claims.py` | `tests/test_sessions_and_auth.py` |
| **SPEC-011** | [Advisor Appointment Booking & Retry Policy (W2)](SPEC-011-advisor-appointment-booking.md) | Hold/confirm, HITL `require_confirmation`, `Idempotency-Key`, retries, events | `advisor/appointments.py`, `mock_api/stock_api.py`, `beauty_advisor/agent.py` | `tests/test_appointments.py` |
| **SPEC-012** | [OpenAPI Tools, BFF Aggregator & Circuit Breaker (W3)](SPEC-012-openapi-tools-bff-and-circuit-breaker.md) | `OpenAPIToolset` allowlist, BFF endpoint, `CircuitBreaker`, typed errors | `advisor/openapi_tools.py`, `advisor/resilience.py`, `advisor/tools.py`, `mock_api/stock_api.py` | `tests/test_openapi_bff_resilience.py` |
| **SPEC-013** | [Safe BigQuery Analytics & GDPR Customer Memory (W4)](SPEC-013-bigquery-safe-analytics-and-customer-memory.md) | Parameterized BQ tool + bytes cap, cross-session memory + GDPR erasure | `advisor/analytics.py`, `advisor/memory.py`, `docs/ADR-004-bigquery-tools-and-memory.md` | `tests/test_bigquery_and_memory.py` |
| **SPEC-014** | [Kafka / Redpanda Event-Driven Integration (W5)](SPEC-014-kafka-event-driven-integration.md) | Redpanda Compose, idempotent consumer, per-key versions, DLQ, Pub/Sub ADR | `advisor/events.py`, `docker-compose.yml`, `docs/ADR-005-kafka-and-pubsub.md` | `tests/test_kafka_events.py` |
| **SPEC-015** | [GCP Cloud Run Deployment & Platform ADR (W6)](SPEC-015-gcp-cloud-run-deployment-and-adr.md) | Cloud Run v2 + Cloud SQL + Secret Manager (plan-only), runbook, ADR-006 | `infra/advisor.tf`, `docs/DEPLOY_RUNBOOK.md`, `docs/ADR-006-cloud-run-vs-agent-engine.md` | `tests/test_infra_invariants.py` |
| **SPEC-016** | [LLMOps KPIs, Honest Cost, Alerts & Eval Gate (W7)](SPEC-016-llmops-kpis-cost-alerts-and-eval-gate.md) | Honest `"unknown"` cost, BQ KPI DDL, SLO alerts, PII-redacted feedback loop, non-zero eval exit | `backend/llmops.py`, `backend/app.py`, `docs/LLMOPS_DASHBOARD.md`, `evals/advisor/run_agent_eval.py` | `tests/test_llmops_and_eval_gate.py` |
| **SPEC-017** | [Real A2A Interoperability & Multi-Language Note (W8)](SPEC-017-a2a-interoperability-and-multilang-note.md) | `/.well-known/agent.json`, `/a2a/tasks/send`, A2A client, polyglot ADK note | `advisor/a2a.py`, `backend/app.py`, `docs/ADK_MULTI_LANGUAGE.md` | `tests/test_a2a_live_protocol.py` |
| **SPEC-018** | [ADK Referent Kit & Agent Skills (W9)](SPEC-018-adk-referent-kit-and-skills.md) | Playbook, starter template, 1-hour workshop, 4 new skills | `docs/ADK_PLAYBOOK.md`, `templates/starter-agent/`, `docs/WORKSHOP_1H.md`, `.agents/skills/` | `tests/test_referent_kit.py` |
| **SPEC-019** | [Real Register/Login & Enriched Auth/LLMOps UI](SPEC-019-real-auth-register-login-and-enriched-ui.md) | `scrypt` users DB, `/auth/register|login|me`, `/ops/summary`, appointment cards & Dev Console | `backend/auth.py`, `backend/app.py`, `backend/static/index.html`, `backend/ui_events.py` | `tests/test_auth_and_ops_ui.py` |

---

### Gabarit pour Nouveau Besoin
Pour tout nouveau développement ou correction de bug, copier [`TEMPLATE.md`](TEMPLATE.md) vers `SPEC-<numéro>-<titre>.md` avant d'écrire la moindre ligne de code.

