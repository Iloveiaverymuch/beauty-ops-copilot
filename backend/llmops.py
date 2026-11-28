"""LLMOps telemetry, honest cost accounting, alerting, and feedback-to-eval loop (W7 / SPEC-016).

Core invariants:
- Unknown cost is NEVER reported as 0.0; when token price env vars are unset, cost is `"unknown"`.
- Per-turn KPIs map cleanly to BigQuery `llmops_turn_kpis` rows for Looker Studio / Cloud Monitoring.
- Thumbs-down turns exported as candidate golden eval cases are strictly PII-redacted first.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from typing import Any, Literal

CostValue = float | Literal["unknown"]

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+33|0)[1-9](?:[\s.-]?\d{2}){4}")
_ID_RE = re.compile(r"\b(?:CMD|CLM|APT|RF|HLD)-[A-Za-z0-9]+\b", re.IGNORECASE)
_CUST_RE = re.compile(r"\bcust-[A-Za-z0-9_-]+\b", re.IGNORECASE)


def _parse_optional_price(env_name: str, explicit: float | None) -> float | None:
    if explicit is not None:
        return float(explicit)
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return None
    val = float(raw)
    return val if val > 0 else None


def compute_turn_cost_eur(
    tokens_in: int,
    tokens_out: int,
    *,
    price_in_per_m: float | None = None,
    price_out_per_m: float | None = None,
) -> CostValue:
    """Compute per-turn LLM cost in EUR, or `"unknown"` when pricing is not configured."""
    p_in = _parse_optional_price("PRICE_EUR_PER_M_INPUT", price_in_per_m)
    p_out = _parse_optional_price("PRICE_EUR_PER_M_OUTPUT", price_out_per_m)
    if p_in is None or p_out is None:
        return "unknown"
    return round((max(0, int(tokens_in)) / 1e6) * p_in + (max(0, int(tokens_out)) / 1e6) * p_out, 6)


def build_bq_kpi_row(record: dict[str, Any]) -> dict[str, Any]:
    """Normalize a backend KPI record into a BigQuery `llmops_turn_kpis` table row."""
    cost = record.get("cost_eur", "unknown")
    return {
        "ts": record.get("ts"),
        "thread_id": record.get("thread_id", ""),
        "turn_id": record.get("turn_id", ""),
        "engine": record.get("engine", ""),
        "latency_ms": int(record.get("latency_ms") or 0),
        "ttft_ms": record.get("ttft_ms"),
        "tokens_in": int(record.get("tokens_in") or 0),
        "tokens_out": int(record.get("tokens_out") or 0),
        "tokens_thinking": int(record.get("tokens_thinking") or 0),
        "cost_eur": None if cost == "unknown" else float(cost),
        "cost_status": "unknown" if cost == "unknown" else "estimated",
        "tool_count": len(record.get("tools") or []),
        "tool_error": bool(record.get("api_unavailable", False)),
        "escalated": bool(record.get("escalated", False)),
        "failed": bool(record.get("failed", False)),
    }


def _percentile(sorted_vals: list[int | float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return float(sorted_vals[idx])


def summarize_kpis(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate turn and feedback KPI records into dashboard-ready metrics."""
    turns = [r for r in records if r.get("kind") in ("turn", "turn_confirm")]
    feedback = [r for r in records if r.get("kind") == "feedback"]

    latencies = sorted(int(r.get("latency_ms") or 0) for r in turns)
    n_turns = len(turns)
    failed = sum(1 for r in turns if r.get("failed"))
    escalated = sum(1 for r in turns if r.get("escalated"))
    tool_errors = sum(1 for r in turns if r.get("api_unavailable"))

    known_costs = [float(r["cost_eur"]) for r in turns if isinstance(r.get("cost_eur"), (int, float))]
    has_unknown_cost = any(r.get("cost_eur") == "unknown" or r.get("cost_eur") is None for r in turns)
    unique_threads = {r.get("thread_id") for r in turns if r.get("thread_id")}

    if not turns or has_unknown_cost or not unique_threads:
        avg_cost_conv: CostValue = "unknown"
    else:
        avg_cost_conv = round(sum(known_costs) / len(unique_threads), 6)

    return {
        "total_turns": n_turns,
        "unique_conversations": len(unique_threads),
        "p50_ms": _percentile(latencies, 0.50),
        "p95_ms": _percentile(latencies, 0.95),
        "error_rate": round(failed / n_turns, 4) if n_turns else 0.0,
        "escalation_rate": round(escalated / n_turns, 4) if n_turns else 0.0,
        "tool_errors": tool_errors,
        "tokens_in_total": sum(int(r.get("tokens_in") or 0) for r in turns),
        "tokens_out_total": sum(int(r.get("tokens_out") or 0) for r in turns),
        "avg_cost_per_conversation": avg_cost_conv,
        "thumbs_up": sum(1 for f in feedback if f.get("rating") == "up"),
        "thumbs_down": sum(1 for f in feedback if f.get("rating") == "down"),
    }


@dataclass(frozen=True)
class AlertThresholds:
    max_error_rate: float = 0.05
    max_p95_ms: float = 10_000.0
    max_cost_per_conversation_eur: float = 0.10


def evaluate_alerts(
    summary: dict[str, Any],
    thresholds: AlertThresholds = AlertThresholds(),
) -> list[dict[str, Any]]:
    """Evaluate LLMOps SLO alerts (error rate, p95 latency, cost per conversation)."""
    alerts: list[dict[str, Any]] = []
    if summary.get("error_rate", 0.0) > thresholds.max_error_rate:
        alerts.append({
            "metric": "error_rate",
            "severity": "critical",
            "value": summary["error_rate"],
            "threshold": thresholds.max_error_rate,
        })
    if summary.get("p95_ms", 0.0) > thresholds.max_p95_ms:
        alerts.append({
            "metric": "p95_ms",
            "severity": "warning",
            "value": summary["p95_ms"],
            "threshold": thresholds.max_p95_ms,
        })
    cost = summary.get("avg_cost_per_conversation")
    if isinstance(cost, (int, float)) and cost > thresholds.max_cost_per_conversation_eur:
        alerts.append({
            "metric": "avg_cost_per_conversation",
            "severity": "warning",
            "value": cost,
            "threshold": thresholds.max_cost_per_conversation_eur,
        })
    return alerts


def anonymize_text(text: str) -> str:
    """Redact common PII & customer identifiers before exporting feedback into eval datasets."""
    out = _EMAIL_RE.sub("[REDACTED_EMAIL]", text or "")
    out = _PHONE_RE.sub("[REDACTED_PHONE]", out)
    out = _ID_RE.sub("[REDACTED_ID]", out)
    out = _CUST_RE.sub("[REDACTED_USER]", out)
    return out


def export_thumbs_down_candidates(
    kpi_records: list[dict[str, Any]],
    transcripts: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """Export thumbs-down turns as anonymized candidate ADK eval cases.

    Args:
        kpi_records: Raw KPI records including `kind == "feedback"` entries.
        transcripts: Mapping `turn_id -> {"query": str, "response": str}`.
    Returns:
        List of candidate eval cases in `evals/adk` schema with all PII redacted.
    """
    candidates: list[dict[str, Any]] = []
    for rec in kpi_records:
        if rec.get("kind") != "feedback" or rec.get("rating") != "down":
            continue
        turn_id = str(rec.get("turn_id") or "")
        tr = transcripts.get(turn_id)
        if not tr:
            continue
        candidates.append({
            "name": f"candidate_feedback_{turn_id}",
            "source_turn_id": turn_id,
            "feedback_comment": anonymize_text(str(rec.get("comment") or "")),
            "data": [
                {
                    "query": anonymize_text(tr.get("query", "")),
                    "observed_response": anonymize_text(tr.get("response", "")),
                }
            ],
        })
    return candidates
