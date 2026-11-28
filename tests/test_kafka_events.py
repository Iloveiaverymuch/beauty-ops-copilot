"""Offline regression tests for W5 (SPEC-014): Kafka/Redpanda event-driven integration,
at-least-once idempotent consumer, per-key version ordering, DLQ poison-message routing,
and appointment.confirmed producer."""
from __future__ import annotations

import json

from advisor.events import (
    APPOINTMENTS_EVENTS_TOPIC,
    CATALOG_DLQ_TOPIC,
    CATALOG_TOPIC,
    CatalogCache,
    CatalogEventConsumer,
    EventEnvelope,
    InMemoryKafkaBroker,
    ProcessedEventStore,
    publish_appointment_confirmed,
)


def test_replaying_same_event_twice_is_idempotent(tmp_path):
    broker = InMemoryKafkaBroker()
    dedup = ProcessedEventStore(tmp_path / "events.db")
    cache = CatalogCache()
    consumer = CatalogEventConsumer(broker, dedup, cache)

    ev = EventEnvelope(
        event_id="evt-stock-001",
        event_type="stock.changed",
        key="LUM-SER-001|lille-centre",
        version=1,
        payload={"sku": "LUM-SER-001", "store": "lille-centre", "quantity": 7},
    )
    # Simulate at-least-once duplicate delivery of the exact same event_id
    broker.publish(CATALOG_TOPIC, ev.key, ev.to_json())
    broker.publish(CATALOG_TOPIC, ev.key, ev.to_json())

    stats = consumer.process_batch()
    assert stats.processed == 1
    assert stats.duplicates == 1
    assert stats.dlq_routed == 0
    assert cache.get_stock("LUM-SER-001", "lille-centre") == 7
    assert cache.refresh_count == 1  # Second delivery changed nothing


def test_product_updated_refreshes_cache_and_ignores_stale_versions(tmp_path):
    broker = InMemoryKafkaBroker()
    dedup = ProcessedEventStore(tmp_path / "events.db")
    cache = CatalogCache()
    consumer = CatalogEventConsumer(broker, dedup, cache)

    v2 = EventEnvelope(
        event_id="evt-prod-v2",
        event_type="product.updated",
        key="LUM-SER-001",
        version=2,
        payload={"sku": "LUM-SER-001", "price_eur": 18.50},
    )
    v1_stale = EventEnvelope(
        event_id="evt-prod-v1-late",
        event_type="product.updated",
        key="LUM-SER-001",
        version=1,
        payload={"sku": "LUM-SER-001", "price_eur": 19.90},
    )
    broker.publish(CATALOG_TOPIC, v2.key, v2.to_json())
    broker.publish(CATALOG_TOPIC, v1_stale.key, v1_stale.to_json())

    stats = consumer.process_batch()
    assert stats.processed == 1
    assert stats.stale_ignored == 1
    assert cache.get_product("LUM-SER-001")["price_eur"] == 18.50


def test_poison_message_goes_to_dlq_without_blocking_valid_events(tmp_path):
    broker = InMemoryKafkaBroker()
    dedup = ProcessedEventStore(tmp_path / "events.db")
    cache = CatalogCache()
    consumer = CatalogEventConsumer(broker, dedup, cache)

    # 1. Corrupt JSON poison message
    broker.publish(CATALOG_TOPIC, "bad-key", "{not valid json!!!")
    # 2. Schema-valid envelope but invalid business payload (negative stock)
    bad_stock = EventEnvelope(
        event_id="evt-bad-stock",
        event_type="stock.changed",
        key="LUM-SER-001|lille-centre",
        version=1,
        payload={"sku": "LUM-SER-001", "store": "lille-centre", "quantity": -5},
    )
    broker.publish(CATALOG_TOPIC, bad_stock.key, bad_stock.to_json())
    # 3. Valid event after poison messages -> must still be processed!
    good = EventEnvelope(
        event_id="evt-good-stock",
        event_type="stock.changed",
        key="LUM-SER-001|lille-centre",
        version=1,
        payload={"sku": "LUM-SER-001", "store": "lille-centre", "quantity": 4},
    )
    broker.publish(CATALOG_TOPIC, good.key, good.to_json())

    stats = consumer.process_batch()
    assert stats.dlq_routed == 2
    assert stats.processed == 1
    assert cache.get_stock("LUM-SER-001", "lille-centre") == 4

    dlq_msgs = broker.messages(CATALOG_DLQ_TOPIC)
    assert len(dlq_msgs) == 2
    reasons = [json.loads(raw)["error_reason"] for _, _, raw in dlq_msgs]
    assert any("deserialization_error" in r for r in reasons)
    assert any("handler_error" in r for r in reasons)


def test_appointment_confirmed_producer_emits_keyed_partitioned_event():
    broker = InMemoryKafkaBroker(num_partitions=4)
    part1, env1 = publish_appointment_confirmed(
        broker,
        appointment_id="APT-12345678",
        slot_id="2026-11-29T14:00",
        store="lille-centre",
        customer_id="cust-alice",
        topic_label="diagnostic",
        idempotency_key="idem-key-1",
    )
    part2, _ = publish_appointment_confirmed(
        broker,
        appointment_id="APT-99999999",
        slot_id="2026-11-29T15:30",
        store="lille-centre",
        customer_id="cust-bob",
        topic_label="routine",
        idempotency_key="idem-key-2",
    )
    assert part1 == part2  # Same store key -> deterministic same partition
    msgs = broker.messages(APPOINTMENTS_EVENTS_TOPIC)
    assert len(msgs) == 2
    parsed = EventEnvelope.from_json(msgs[0][2])
    assert parsed.event_type == "appointment.confirmed"
    assert parsed.payload["appointment_id"] == "APT-12345678"
    assert parsed.event_id == env1.event_id


def test_dedup_survives_consumer_restart(tmp_path):
    db = tmp_path / "restart_events.db"
    broker = InMemoryKafkaBroker()
    cache = CatalogCache()

    ev = EventEnvelope(
        event_id="evt-restart-1",
        event_type="stock.changed",
        key="DER-SER-008|paris-rivoli",
        version=1,
        payload={"sku": "DER-SER-008", "store": "paris-rivoli", "quantity": 12},
    )
    broker.publish(CATALOG_TOPIC, ev.key, ev.to_json())
    c1 = CatalogEventConsumer(broker, ProcessedEventStore(db), cache, group_id="g1")
    assert c1.process_batch().processed == 1

    # Simulate consumer restart / offset rewind (new group replays the same topic from offset 0)
    c2 = CatalogEventConsumer(broker, ProcessedEventStore(db), cache, group_id="g2")
    stats2 = c2.process_batch()
    assert stats2.processed == 0 and stats2.duplicates == 1
    assert cache.refresh_count == 1
