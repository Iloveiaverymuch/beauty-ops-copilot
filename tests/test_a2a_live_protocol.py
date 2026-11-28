"""Offline end-to-end A2A protocol tests for W8 (SPEC-017)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from advisor.a2a import call_lea_over_a2a
from backend.auth import issue_token


def test_a2a_well_known_agent_card_discovery():
    import backend.app as api

    client = TestClient(api.app)
    res = client.get("/.well-known/agent.json")
    assert res.status_code == 200
    card = res.json()
    assert card["agent_id"] == "retail-advisor-lea-v1"
    cap_names = {c["name"] for c in card["capabilities"]}
    assert "deterministic_quote_generation" in cap_names


def test_a2a_tasks_send_requires_authentication():
    import backend.app as api

    client = TestClient(api.app)
    res = client.post(
        "/a2a/tasks/send",
        json={
            "jsonrpc": "2.0",
            "id": "rpc-1",
            "method": "tasks/send",
            "params": {"id": "t-1", "capability": "deterministic_quote_generation", "arguments": {"sku": "LUM-SER-001", "days": 60}},
        },
    )
    assert res.status_code == 401


def test_copilot_calls_lea_over_a2a_end_to_end(monkeypatch, tmp_path):
    import advisor.tools as advisor_tools
    import backend.app as api

    # Provide offline catalog fixture so estimate_quantity needs zero BigQuery calls
    fake_catalog = {
        "LUM-SER-001": {
            "sku": "LUM-SER-001",
            "name": "Sérum Éclat",
            "size_ml": 30,
            "usage_ml_per_day": 1.0,
            "routine_moment": "matin_et_soir",
            "price_eur": 12.90,
            "promo_price_eur": 9.90,
        }
    }
    monkeypatch.setattr(advisor_tools.store, "public_products", lambda: fake_catalog)
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)

    client = TestClient(api.app)
    token = issue_token("copilot-service", "reviewer")
    task = call_lea_over_a2a(
        "deterministic_quote_generation",
        {"sku": "LUM-SER-001", "days": 60},
        token=token,
        client=client,
    )
    assert task["status"]["state"] == "completed"
    quote = task["artifacts"][0]["parts"][0]["data"]
    assert quote["status"] == "ok"
    assert quote["units"] == 2
    assert quote["total_eur"] == 19.8


def test_a2a_client_rejects_unadvertised_capability():
    import backend.app as api

    client = TestClient(api.app)
    token = issue_token("copilot-service", "reviewer")
    res = call_lea_over_a2a("delete_all_users", {}, token=token, client=client)
    assert res["status"] == "error"
    assert res["error_type"] == "capability_not_advertised"
