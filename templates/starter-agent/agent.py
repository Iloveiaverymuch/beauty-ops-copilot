"""Minimal copy-ready Google ADK 2.13 starter agent (W9 Referent Kit).

Demonstrates:
- Explicit typed tool signature with input validation (never raises raw exceptions).
- Identity read strictly from `tool_context.state["user:id"]` (anti-IDOR).
- Ephemeral turn tracking under `temp:` prefix.
"""
from __future__ import annotations

import re
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.tools import ToolContext

_ORDERS = {
    "ORD-1001": {"owner_id": "cust-alice", "status": "shipped", "eta": "2026-12-01"},
    "ORD-1002": {"owner_id": "cust-bob", "status": "preparing", "eta": "2026-12-03"},
}
_ORDER_RE = re.compile(r"^ORD-\d{4}$")


def check_order_status(order_id: str, tool_context: ToolContext | None = None) -> dict[str, Any]:
    """Look up the status of an order belonging to the authenticated customer.

    Args:
        order_id: Order reference in format ORD-1234.
    Returns:
        {"status": "ok", "order_id", "order_status", "eta"} or {"status": "error"|"forbidden", ...}.
    """
    state = getattr(tool_context, "state", None) if tool_context is not None else None
    user_id = str(state.get("user:id") or "").strip() if state is not None else ""
    if not user_id:
        return {"status": "error", "error_type": "missing_user_context", "message": "Missing user:id in session state."}

    clean_id = (order_id or "").strip().upper()
    if not _ORDER_RE.match(clean_id):
        return {"status": "error", "error_type": "invalid_order_id", "message": "Order ID must match ORD-1234."}

    if state is not None:
        state["temp:last_order_lookup"] = clean_id

    order = _ORDERS.get(clean_id)
    if order is None:
        return {"status": "error", "error_type": "not_found", "message": f"Order {clean_id} not found."}
    if order["owner_id"] != user_id:
        return {"status": "forbidden", "error_type": "ownership_mismatch", "message": "Access denied."}

    return {"status": "ok", "order_id": clean_id, "order_status": order["status"], "eta": order["eta"]}


def build_starter_app(model: Any = "gemini-2.0-flash") -> App:
    agent = LlmAgent(
        name="starter_assistant",
        model=model,
        instruction="You are a concise retail order assistant. Always use check_order_status for order questions.",
        tools=[check_order_status],
    )
    return App(name="starter_agent_app", root_agent=agent)
