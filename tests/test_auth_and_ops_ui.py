"""Offline regression tests for SPEC-019: real register/login (scrypt), anti-privilege-escalation,
session profile seeding, /ops/summary RBAC, and appointment UI event mapping."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.auth import session_owners, users_store
from backend.ui_events import ui_event_for_tool_result


def _setup_mem(monkeypatch, tmp_path):
    monkeypatch.setenv("SESSIONS", "memory")
    monkeypatch.setenv("BACKEND_DATA_DIR", str(tmp_path))
    users_store.clear_memory()
    session_owners.clear_memory()
    import backend.app as api

    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    return api, TestClient(api.app)


def test_register_creates_customer_only_and_rejects_duplicate_email(monkeypatch, tmp_path):
    _, client = _setup_mem(monkeypatch, tmp_path)

    r1 = client.post(
        "/auth/register",
        json={
            "email": "claire@example.com",
            "password": "StrongPassword123!",
            "display_name": "Claire",
            "store": "lille-centre",
            "role": "reviewer",  # Attempted privilege escalation must be ignored
        },
    )
    assert r1.status_code == 200
    body = r1.json()
    assert body["token"]
    assert body["user"]["role"] == "customer"
    assert body["user"]["store"] == "lille-centre"

    # Duplicate email -> 409 Conflict
    r2 = client.post(
        "/auth/register",
        json={
            "email": "claire@example.com",
            "password": "AnotherPassword123!",
            "display_name": "Claire 2",
            "store": "paris-rivoli",
        },
    )
    assert r2.status_code == 409


def test_login_verifies_scrypt_password_and_auth_me_returns_profile(monkeypatch, tmp_path):
    _, client = _setup_mem(monkeypatch, tmp_path)
    client.post(
        "/auth/register",
        json={"email": "luc@example.com", "password": "MySecretPassword9", "display_name": "Luc", "store": "lyon-part-dieu"},
    )

    bad = client.post("/auth/login", json={"email": "luc@example.com", "password": "wrong-password"})
    assert bad.status_code == 401

    ok = client.post("/auth/login", json={"email": "luc@example.com", "password": "MySecretPassword9"})
    assert ok.status_code == 200
    tok = ok.json()["token"]

    assert client.get("/auth/me").status_code == 401
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "luc@example.com"
    assert me.json()["user"]["store"] == "lyon-part-dieu"


def test_two_registered_users_cannot_hijack_each_others_session(monkeypatch, tmp_path):
    api, client = _setup_mem(monkeypatch, tmp_path)

    class Fake:
        name = "fake"

        async def stream(self, thread_id, message, user_id="anonymous"):
            yield {"type": "text", "delta": f"hi {user_id}"}

    monkeypatch.setitem(api.ENGINES, "adk", Fake())

    tok_a = client.post(
        "/auth/register",
        json={"email": "u1@example.com", "password": "Password1111!", "display_name": "U1"},
    ).json()["token"]
    tok_b = client.post(
        "/auth/register",
        json={"email": "u2@example.com", "password": "Password2222!", "display_name": "U2"},
    ).json()["token"]

    r_a = client.post("/chat/sync", json={"message": "hello"}, headers={"Authorization": f"Bearer {tok_a}"})
    assert r_a.status_code == 200
    tid = r_a.json()["thread_id"]

    # User B tries to resume User A's thread -> 403 Forbidden
    r_b = client.post(
        "/chat/sync",
        json={"message": "steal", "thread_id": tid},
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert r_b.status_code == 403


def test_ops_summary_enforces_reviewer_rbac_and_returns_live_metrics(monkeypatch, tmp_path):
    _, client = _setup_mem(monkeypatch, tmp_path)
    # Seed a KPI line + thumbs-down feedback with PII
    (tmp_path / "kpi.jsonl").write_text(
        json.dumps({"kind": "turn", "thread_id": "t1", "turn_id": "x1", "latency_ms": 1200, "cost_eur": "unknown", "failed": False}) + "\n"
        + json.dumps({"kind": "feedback", "thread_id": "t1", "turn_id": "x1", "rating": "down", "comment": "mail alice@test.fr CMD-1002"}) + "\n",
        encoding="utf-8",
    )

    # 1. Anonymous -> 401
    assert client.get("/ops/summary").status_code == 401

    # 2. Registered customer -> 403
    cust_tok = client.post(
        "/auth/register",
        json={"email": "buyer@example.com", "password": "Password1234!", "display_name": "Buyer"},
    ).json()["token"]
    assert client.get("/ops/summary", headers={"Authorization": f"Bearer {cust_tok}"}).status_code == 403

    # 3. Reviewer -> 200 with KPIs, honest "unknown" cost, circuit breaker, and PII-redacted feedback
    monkeypatch.setenv("SEED_DEMO_REVIEWER", "1")
    rev_login = client.post("/auth/login", json={"email": "ops@retail-group.com", "password": "OpsReview2026!"})
    assert rev_login.status_code == 200
    rev_tok = rev_login.json()["token"]

    ops = client.get("/ops/summary", headers={"Authorization": f"Bearer {rev_tok}"})
    assert ops.status_code == 200
    data = ops.json()
    assert data["kpis"]["total_turns"] == 1
    assert data["kpis"]["avg_cost_per_conversation"] == "unknown"
    assert data["circuit_breaker"]["state"] == "closed"
    assert data["a2a"]["agent_id"] == "retail-advisor-lea-v1"
    fb_blob = str(data["anonymized_thumbs_down"])
    assert "alice@test.fr" not in fb_blob and "CMD-1002" not in fb_blob
    assert "[REDACTED_EMAIL]" in fb_blob and "[REDACTED_ID]" in fb_blob


def test_appointment_ui_events_mapped_deterministically():
    slots_ev = ui_event_for_tool_result(
        "list_appointment_slots",
        {"status": "ok", "store": "lille-centre", "date": "2026-12-05", "slots": [{"slot_id": "2026-12-05T14:00"}]},
    )
    assert slots_ev["event"] == "appointment_slots"

    booked_ev = ui_event_for_tool_result(
        "book_advisor_appointment",
        {"status": "confirmed", "appointment_id": "APT-12345678", "slot_id": "2026-12-05T14:00", "store_name": "Lille Centre", "duplicate": False},
    )
    assert booked_ev["event"] == "appointment_confirmed"
    assert booked_ev["data"]["appointment_id"] == "APT-12345678"
