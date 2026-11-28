"""Offline regression tests for W4 (SPEC-013): safe read-only BigQuery analytics tool
(injection prevention, parameterized queries, bytes-billed cap, bounds) and cross-session
customer memory (TTL expiry, user isolation, GDPR hard deletion)."""
from __future__ import annotations

import inspect
from types import SimpleNamespace

from advisor.analytics import top_products_by_skin_type
from advisor.memory import (
    CustomerMemoryStore,
    build_memory_service,
    forget_customer_memory,
    get_customer_preferences,
    save_customer_preference,
)


class _FakeBQJob:
    def __init__(self, rows=None, error: Exception | None = None):
        self._rows = rows or []
        self._error = error
        self.timeout_seen = None

    def result(self, timeout=None):
        self.timeout_seen = timeout
        if self._error is not None:
            raise self._error
        return self._rows


class _FakeBQClient:
    def __init__(self, rows=None, error: Exception | None = None):
        self.calls: list[tuple[str, object]] = []
        self._rows = rows or []
        self._error = error

    def query(self, sql, job_config=None):
        self.calls.append((sql, job_config))
        return _FakeBQJob(rows=self._rows, error=self._error)


def test_bq_rejects_sql_injection_before_query_execution():
    fake = _FakeBQClient()
    res = top_products_by_skin_type("dry' OR 1=1; DROP TABLE products; --", client=fake)
    assert res["status"] == "error"
    assert res["error_type"] == "invalid_parameter"
    assert len(fake.calls) == 0  # Rejected before BigQuery is ever touched


def test_bq_uses_parameterized_query_and_enforces_bytes_cap_and_row_limit():
    rows = [
        {"sku": "LUM-SER-001", "name": "Sérum Éclat", "brand": "Lumière", "price_eur": 19.9, "total_units": 120},
        {"sku": "AQU-CRE-002", "name": "Crème Hydra", "brand": "Aqua", "price_eur": 15.9, "total_units": 95},
    ]
    fake = _FakeBQClient(rows=rows)
    res = top_products_by_skin_type("sensitive", days=30, limit=5, client=fake, max_bytes_billed=5_000_000)

    assert res["status"] == "ok"
    assert res["count"] == 2
    assert res["bytes_billed_cap"] == 5_000_000
    assert len(fake.calls) == 1

    sql, cfg = fake.calls[0]
    assert "@skin_type" in sql and "@days" in sql and "@limit" in sql
    assert "sensitive" not in sql  # Never interpolated into SQL text
    assert cfg.maximum_bytes_billed == 5_000_000
    assert cfg.use_legacy_sql is False
    params = {p.name: p.value for p in cfg.query_parameters}
    assert params == {"skin_type": "sensitive", "days": 30, "limit": 5}


def test_bq_handles_bytes_limit_exceeded_cleanly():
    fake = _FakeBQClient(error=RuntimeError("400 Query exceeded limit for bytes billed: 10485760."))
    res = top_products_by_skin_type("dry", days=30, limit=5, client=fake)
    assert res["status"] == "error"
    assert res["error_type"] == "bytes_limit_exceeded"


def test_bq_clamps_invalid_days_and_limit_bounds():
    fake = _FakeBQClient()
    assert top_products_by_skin_type("dry", days=0, client=fake)["error_type"] == "invalid_parameter"
    assert top_products_by_skin_type("dry", days=365, client=fake)["error_type"] == "invalid_parameter"
    assert top_products_by_skin_type("dry", limit=0, client=fake)["error_type"] == "invalid_parameter"
    assert top_products_by_skin_type("dry", limit=100, client=fake)["error_type"] == "invalid_parameter"
    assert len(fake.calls) == 0


def test_memory_persists_across_sessions_and_enforces_key_allowlist(tmp_path):
    store = CustomerMemoryStore(db_path=tmp_path / "mem.db")
    # Identity must NOT be in LLM-visible parameters
    assert "user_id" not in inspect.signature(save_customer_preference).parameters
    assert "user_id" not in inspect.signature(forget_customer_memory).parameters

    sess1_ctx = SimpleNamespace(state={"user:id": "cust-alice"})
    r1 = save_customer_preference("skin_type", "sensitive", tool_context=sess1_ctx, store=store)
    assert r1["status"] == "ok" and r1["key"] == "skin_type"

    bad = save_customer_preference("credit_card", "4242", tool_context=sess1_ctx, store=store)
    assert bad["status"] == "error" and bad["error_type"] == "invalid_key"

    # New session for same customer reads persisted memory
    sess2_ctx = SimpleNamespace(state={"user:id": "cust-alice"})
    prefs = get_customer_preferences(tool_context=sess2_ctx, store=store)
    assert prefs["status"] == "ok"
    assert prefs["preferences"] == {"skin_type": "sensitive"}


def test_memory_respects_ttl_expiration(tmp_path):
    store = CustomerMemoryStore(db_path=tmp_path / "mem_ttl.db")
    t0 = 1_700_000_000.0
    store.save("cust-alice", "preferred_store", "lille-centre", retention_days=1, now=t0)

    # Active before TTL
    assert store.get_all("cust-alice", now=t0 + 3600) == {"preferred_store": "lille-centre"}
    # Expired after 1 day
    assert store.get_all("cust-alice", now=t0 + 86401) == {}


def test_memory_enforces_cross_customer_isolation(tmp_path):
    store = CustomerMemoryStore(db_path=tmp_path / "mem_iso.db")
    alice = SimpleNamespace(state={"user:id": "cust-alice"})
    bob = SimpleNamespace(state={"user:id": "cust-bob"})

    save_customer_preference("allergies", "fragrance", tool_context=alice, store=store)
    save_customer_preference("skin_type", "oily", tool_context=bob, store=store)

    assert get_customer_preferences(tool_context=alice, store=store)["preferences"] == {"allergies": "fragrance"}
    assert get_customer_preferences(tool_context=bob, store=store)["preferences"] == {"skin_type": "oily"}


def test_memory_gdpr_forget_me_hard_deletes_user_data(tmp_path):
    store = CustomerMemoryStore(db_path=tmp_path / "mem_gdpr.db")
    alice = SimpleNamespace(state={"user:id": "cust-alice"})
    bob = SimpleNamespace(state={"user:id": "cust-bob"})

    save_customer_preference("skin_type", "dry", tool_context=alice, store=store)
    save_customer_preference("preferred_store", "lille-centre", tool_context=alice, store=store)
    save_customer_preference("skin_type", "normal", tool_context=bob, store=store)

    erased = forget_customer_memory(tool_context=alice, store=store)
    assert erased["status"] == "deleted" and erased["deleted_count"] == 2
    assert get_customer_preferences(tool_context=alice, store=store)["preferences"] == {}
    # Bob's data is untouched
    assert get_customer_preferences(tool_context=bob, store=store)["preferences"] == {"skin_type": "normal"}
    # Also verify ADK InMemoryMemoryService factory works offline
    svc = build_memory_service("in_memory")
    assert svc is not None
