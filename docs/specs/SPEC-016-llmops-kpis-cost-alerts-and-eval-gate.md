# SPEC-016: LLMOps — Honest Cost Accounting, KPIs, Alerts, Feedback Loop & Eval Gate (W7)

## 1. Problem Statement & Motivation
- **Context**: Per-turn KPI telemetry (`backend/app.py`, `backend/llmops.py`), BigQuery dashboard/alerting (`docs/LLMOPS_DASHBOARD.md`), feedback loop, and evaluation gate exit codes (`evals/advisor/run_agent_eval.py`, `evals/adk/run_adk_eval.py`).
- **Root Cause / Limitation**:
  1. `backend/app.py` defaults unconfigured token rates to `0`, reporting `cost_eur: 0.0` instead of `"unknown"` (Handover P2).
  2. No BigQuery KPI table schema, p50/p95/alert evaluator, or anonymized thumbs-down export for building candidate golden eval cases.
  3. `evals/advisor/run_agent_eval.py` exits `0` even when cases fail (Handover P2).

## 2. Proposed Behavior
1. **Honest Cost Accounting (`backend/llmops.py` + `backend/app.py`)**:
   - `compute_turn_cost_eur(tokens_in, tokens_out, price_in_per_m, price_out_per_m)` returns `"unknown"` whenever pricing env vars are unset, and exact EUR rounded to 6 decimals when configured.
2. **KPI Aggregation, BigQuery Row Schema & Alerts (`backend/llmops.py`, `docs/LLMOPS_DASHBOARD.md`)**:
   - `build_bq_kpi_row(record)` normalizes per-turn KPI records for BigQuery `llmops_turn_kpis`.
   - `summarize_kpis(records)` computes `p50_ms`, `p95_ms`, `error_rate`, `escalation_rate`, `thumbs_up`, `thumbs_down`, and `avg_cost_per_conversation` (reporting `"unknown"` if pricing was unconfigured).
   - `evaluate_alerts(summary, thresholds)` triggers alerts on `error_rate > 0.05`, `p95_ms > 10000`, and `avg_cost_per_conversation > 0.10`.
   - `docs/LLMOPS_DASHBOARD.md` provides the BigQuery DDL, Looker Studio / Cloud Monitoring SQL queries, and alert policy thresholds.
3. **Anonymized Feedback-to-Golden-Case Loop (`backend/llmops.py`)**:
   - `export_thumbs_down_candidates(kpi_records, transcripts)` selects `rating == "down"` turns, redacts PII (emails, phone numbers, `CMD-*`/`CLM-*`/`APT-*` IDs, `cust-*` IDs), and produces candidate ADK eval cases.
4. **Non-Zero Eval Gate (`evals/advisor/run_agent_eval.py`)**:
   - Exits `1` whenever any eval case fails (`ok < len(report)`).

## 3. Verification & Acceptance Criteria
- [ ] `tests/test_llmops_and_eval_gate.py` verifies:
  - Unconfigured token pricing yields `cost_eur == "unknown"` (never `0.0`); configured pricing yields exact EUR.
  - `summarize_kpis` computes p50/p95 latency, error/escalation rates, thumbs counts, and `evaluate_alerts` triggers on threshold breach.
  - `export_thumbs_down_candidates` exports only thumbs-down turns and redacts emails, phones, order/claim/customer IDs.
  - Injecting a behavioral regression into `evals/adk/run_adk_eval.py` (`validate_turn_behavior`) causes the gate to fail with non-zero exit code.
- [ ] `docs/LLMOPS_DASHBOARD.md` written with BigQuery DDL + dashboard SQL queries.
- [ ] `uv run scripts/verify.py` passes + `docs/PROJECT_HANDOVER.md` + `docs/learning/W07-llmops-kpis-cost-and-eval-gate.md` updated.

## 4. Rollback & Migration Plan
- Additive module (`backend/llmops.py`) and non-breaking JSON field change (`cost_eur: "unknown"` when unconfigured).
