"""Offline regression tests for W7 (SPEC-016): honest cost accounting, KPI aggregation,
BigQuery row normalization, SLO alerts, anonymized thumbs-down export, and non-zero eval gate."""
from __future__ import annotations

import sys

from backend.llmops import (
    AlertThresholds,
    build_bq_kpi_row,
    compute_turn_cost_eur,
    evaluate_alerts,
    export_thumbs_down_candidates,
    summarize_kpis,
)


def test_honest_cost_accounting_returns_unknown_when_unconfigured(monkeypatch):
    monkeypatch.delenv("PRICE_EUR_PER_M_INPUT", raising=False)
    monkeypatch.delenv("PRICE_EUR_PER_M_OUTPUT", raising=False)
    assert compute_turn_cost_eur(4000, 300) == "unknown"

    row = build_bq_kpi_row({"turn_id": "t1", "latency_ms": 500, "tokens_in": 4000, "tokens_out": 300, "cost_eur": "unknown"})
    assert row["cost_eur"] is None
    assert row["cost_status"] == "unknown"


def test_honest_cost_accounting_computes_eur_when_configured(monkeypatch):
    monkeypatch.setenv("PRICE_EUR_PER_M_INPUT", "0.10")
    monkeypatch.setenv("PRICE_EUR_PER_M_OUTPUT", "0.40")
    cost = compute_turn_cost_eur(100_000, 50_000)
    assert cost == 0.03


def test_kpi_summary_and_slo_alerts_fire_on_breach():
    records = [
        {"kind": "turn", "thread_id": "c1", "turn_id": "t1", "latency_ms": 2000, "tokens_in": 1000, "tokens_out": 200,
         "cost_eur": 0.08, "failed": False, "escalated": False, "api_unavailable": False},
        {"kind": "turn", "thread_id": "c1", "turn_id": "t2", "latency_ms": 12500, "tokens_in": 1500, "tokens_out": 300,
         "cost_eur": 0.06, "failed": True, "escalated": True, "api_unavailable": True},
        {"kind": "feedback", "thread_id": "c1", "turn_id": "t1", "rating": "up"},
        {"kind": "feedback", "thread_id": "c1", "turn_id": "t2", "rating": "down", "comment": "trop lent"},
    ]
    summary = summarize_kpis(records)
    assert summary["total_turns"] == 2
    assert summary["p50_ms"] == 2000.0
    assert summary["p95_ms"] == 12500.0
    assert summary["error_rate"] == 0.5
    assert summary["escalation_rate"] == 0.5
    assert summary["thumbs_up"] == 1 and summary["thumbs_down"] == 1
    assert summary["avg_cost_per_conversation"] == 0.14

    alerts = evaluate_alerts(summary, AlertThresholds(max_error_rate=0.05, max_p95_ms=10_000, max_cost_per_conversation_eur=0.10))
    metrics = {a["metric"] for a in alerts}
    assert metrics == {"error_rate", "p95_ms", "avg_cost_per_conversation"}


def test_kpi_summary_keeps_cost_unknown_if_any_turn_unpriced():
    records = [
        {"kind": "turn", "thread_id": "c1", "turn_id": "t1", "latency_ms": 1000, "cost_eur": "unknown", "failed": False},
    ]
    summary = summarize_kpis(records)
    assert summary["avg_cost_per_conversation"] == "unknown"
    assert evaluate_alerts(summary) == []


def test_export_thumbs_down_candidates_redacts_pii():
    kpis = [
        {"kind": "feedback", "turn_id": "t_up", "rating": "up", "comment": "super"},
        {"kind": "feedback", "turn_id": "t_down", "rating": "down",
         "comment": "Mon mail alice@example.com et tel 06 12 34 56 78 pour CMD-1002"},
    ]
    transcripts = {
        "t_up": {"query": "bonjour", "response": "bonjour"},
        "t_down": {
            "query": "Client cust-alice demande remboursement CLM-AB12CD sur CMD-1002",
            "response": "Contactez alice@example.com au +33612345678",
        },
    }
    exported = export_thumbs_down_candidates(kpis, transcripts)
    assert len(exported) == 1
    blob = str(exported[0])
    for secret in ("alice@example.com", "06 12 34 56 78", "+33612345678", "CMD-1002", "CLM-AB12CD", "cust-alice"):
        assert secret not in blob
    assert "[REDACTED_EMAIL]" in blob
    assert "[REDACTED_PHONE]" in blob
    assert "[REDACTED_ID]" in blob
    assert "[REDACTED_USER]" in blob


def test_adk_eval_gate_exits_nonzero_on_injected_regression(monkeypatch):
    import evals.adk.run_adk_eval as gate

    real_run = gate.run_offline_case

    def injected_regression(case_name: str, query: str):
        res = real_run(case_name, query)
        if case_name == "off_topic_no_tools_redirection":
            res.passed = False
            res.errors = ["Injected regression: off-topic leak"]
        return res

    monkeypatch.setattr(gate, "run_offline_case", injected_regression)
    monkeypatch.setattr(sys, "argv", ["run_adk_eval", "--offline"])
    assert gate.main() != 0
