# W7 — LLMOps: Honest Cost, KPIs, Alerts, Feedback Loop & Eval Gate

## Problem
Shipping an agent without per-turn KPIs, honest cost accounting, alerting, and a failing CI eval gate turns regressions into silent customer incidents. Reporting `cost_eur: 0.0` when pricing is unconfigured hides real spend, and an eval script that exits `0` on failure gives false confidence in CI.

## Mental Model (One Line)
Log structured non-PII KPIs per turn (with `"unknown"` when cost isn't configured), alert on error rate / p95 / cost, turn anonymized thumbs-down turns into golden eval cases, and make every eval gate exit non-zero on regression.

## How It Fails
- **`cost_eur = 0.0` default**: Dashboards show €0 spend when pricing env vars are missing, masking token bloat.
- **Unredacted feedback export**: Copying thumbs-down conversations straight into git eval fixtures leaks customer emails, phones, and order IDs.
- **Exit code `0` on eval failure**: CI turns green even when a prompt change introduces an off-topic leak or broken tool call.

## How It Is Measured
- `tests/test_llmops_and_eval_gate.py` verifies:
  1. `compute_turn_cost_eur` returns `"unknown"` when rates are unset and exact EUR when configured.
  2. `summarize_kpis` + `evaluate_alerts` compute p50/p95, error rate, and trigger alerts on threshold breaches.
  3. `export_thumbs_down_candidates` exports only `rating == "down"` turns with emails, phones, order/claim/customer IDs redacted.
  4. Injecting a regression into `evals/adk/run_adk_eval.py` causes a non-zero exit code.

## Where It Lives in the Code
- LLMOps core & redaction: `backend/llmops.py`
- Backend cost wiring: `backend/app.py`
- Non-zero eval exit: `evals/advisor/run_agent_eval.py`, `evals/adk/run_adk_eval.py`
- BigQuery DDL & dashboard SQL: `docs/LLMOPS_DASHBOARD.md`
- Spec & tests: `docs/specs/SPEC-016-llmops-kpis-cost-alerts-and-eval-gate.md`, `tests/test_llmops_and_eval_gate.py`
