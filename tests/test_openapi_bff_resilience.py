"""Offline contract, BFF, and circuit-breaker fault-injection tests for W3 (SPEC-012)."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import advisor.tools as tools
import mock_api.stock_api as stock_api
from advisor.openapi_tools import READ_ONLY_OPERATIONS, build_retail_openapi_toolset
from advisor.resilience import CircuitBreaker


@pytest.fixture(autouse=True)
def _reset_breaker():
    tools._retail_breaker.reset()
    stock_api.FAULT["mode"] = "none"
    yield
    tools._retail_breaker.reset()
    stock_api.FAULT["mode"] = "none"


def test_openapi_toolset_exposes_only_read_only_allowlist():
    toolset = build_retail_openapi_toolset(base_url="http://testserver")
    generated = asyncio.run(toolset.get_tools())
    names = {t.name for t in generated}

    assert names == set(READ_ONLY_OPERATIONS)
    # Admin & write operations must NEVER be exposed through the read-only OpenAPI toolset
    for forbidden in ("set_fault", "refund", "hold_slot", "confirm_slot", "order"):
        assert not any(forbidden in n for n in names)


def test_openapi_generated_tools_execute_contract_offline():
    """Execute ADK RestApiTools directly against stock_api via httpx.ASGITransport (zero sockets)."""
    transport = httpx.ASGITransport(app=stock_api.app)

    def client_factory(**kwargs):
        kwargs.pop("transport", None)
        return httpx.AsyncClient(transport=transport, base_url="http://testserver", **kwargs)

    toolset = build_retail_openapi_toolset(
        base_url="http://testserver",
        httpx_client_factory=client_factory,
    )

    async def run():
        generated = {t.name: t for t in await toolset.get_tools()}
        ctx = SimpleNamespace(state={})

        stores_res = await generated["get_stores"].run_async(args={}, tool_context=ctx)
        assert isinstance(stores_res, list) and any(s["id"] == "lille-centre" for s in stores_res)

        bff_res = await generated["get_product_fulfillment"].run_async(
            args={"sku": "LUM-SER-001", "store": "lille-centre", "postcode": "59000"},
            tool_context=ctx,
        )
        assert bff_res["sku"] == "LUM-SER-001"
        assert bff_res["product"]["price_eur"] > 0
        assert bff_res["stock"]["store"] == "lille-centre"
        assert bff_res["delivery"]["deliverable"] is True

    asyncio.run(run())


def test_bff_aggregator_returns_product_stock_and_delivery_in_one_call(monkeypatch):
    monkeypatch.setattr(tools, "_http", TestClient(stock_api.app))
    res = tools.get_product_fulfillment("LUM-SER-001", "lille-centre", "59000")
    assert res["status"] == "ok"
    assert res["product"]["sku"] == "LUM-SER-001"
    assert res["stock"]["store"] == "lille-centre"
    assert res["delivery"]["postcode"] == "59000"
    assert res["delivery"]["deliverable"] is True

    bad_pc = tools.get_product_fulfillment("LUM-SER-001", "lille-centre", "ABC")
    assert bad_pc["status"] == "error" and bad_pc["error_type"] == "validation_error"


def test_bff_reduces_tool_calls_and_payload_bytes_vs_granular():
    client = TestClient(stock_api.app)
    skus = sorted(stock_api.PRODUCTS_BY_SKU)[:10]
    gran_bytes = 0
    bff_bytes = 0
    for sku in skus:
        p = stock_api.PRODUCTS_BY_SKU[sku]
        s = client.get(f"/stock/{sku}", params={"store": "lille-centre"}).json()
        d = client.get("/delivery", params={"sku": sku, "postcode": "59000"}).json()
        gran_bytes += len(json.dumps({"status": "ok", "product": p}))
        gran_bytes += len(json.dumps({"status": "ok", **s}))
        gran_bytes += len(json.dumps({"status": "ok", **d}))

        b = client.get(
            f"/bff/product-fulfillment/{sku}", params={"store": "lille-centre", "postcode": "59000"}
        ).json()
        bff_bytes += len(json.dumps({"status": "ok", **b}))

    assert bff_bytes < gran_bytes


def test_circuit_breaker_trips_after_five_503s_and_fast_fails(monkeypatch):
    http_calls = []

    def always_503(url, params=None):
        http_calls.append(url)
        return httpx.Response(503, json={"detail": "down"})

    monkeypatch.setattr(tools, "_http", SimpleNamespace(get=always_503))
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    breaker = CircuitBreaker(failure_threshold=5, recovery_timeout_s=30.0)
    monkeypatch.setattr(tools, "_retail_breaker", breaker)

    # 5 consecutive failing tool calls trip the breaker
    for _ in range(5):
        r = tools.check_availability("LUM-SER-001", "lille-centre")
        assert r["status"] == "unavailable"
        assert r["error_type"] == "upstream_5xx"
        assert r["retryable"] is True

    assert breaker.state == "open"
    calls_before_fast_fail = len(http_calls)

    # 6th call MUST fast-fail immediately with ZERO HTTP attempts
    r6 = tools.check_availability("LUM-SER-001", "lille-centre")
    assert r6["status"] == "unavailable"
    assert r6["error_type"] == "circuit_open"
    assert r6["retryable"] is False
    assert len(http_calls) == calls_before_fast_fail


def test_circuit_breaker_half_open_recovery_after_timeout(monkeypatch):
    now = [100.0]
    breaker = CircuitBreaker(failure_threshold=2, recovery_timeout_s=30.0, clock=lambda: now[0])
    monkeypatch.setattr(tools, "_retail_breaker", breaker)
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)

    def fail_503(url, params=None):
        return httpx.Response(503)

    monkeypatch.setattr(tools, "_http", SimpleNamespace(get=fail_503))
    tools.check_availability("LUM-SER-001", "lille-centre")
    tools.check_availability("LUM-SER-001", "lille-centre")
    assert breaker.state == "open"

    # Advance virtual clock past recovery_timeout_s -> half_open
    now[0] += 31.0
    assert breaker.state == "half_open"

    # Probe succeeds -> breaker closes
    monkeypatch.setattr(tools, "_http", TestClient(stock_api.app))
    ok = tools.check_availability("LUM-SER-001", "lille-centre")
    assert ok["status"] == "ok"
    assert breaker.state == "closed"
    assert breaker.failure_count == 0


def test_404_does_not_trip_circuit_breaker_and_is_not_retried(monkeypatch):
    http_calls = []

    def always_404(url, params=None):
        http_calls.append(url)
        return httpx.Response(404, json={"detail": "unknown sku"})

    monkeypatch.setattr(tools, "_http", SimpleNamespace(get=always_404))
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout_s=30.0)
    monkeypatch.setattr(tools, "_retail_breaker", breaker)

    for _ in range(5):
        r = tools.check_availability("UNKNOWN-SKU", "lille-centre")
        assert r["status"] == "unavailable"
        assert r["error_type"] == "upstream_4xx"
        assert r["retryable"] is False

    assert len(http_calls) == 5  # 1 attempt per call (never retried)
    assert breaker.state == "closed"  # 4xx never trips the breaker
