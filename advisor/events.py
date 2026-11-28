"""Event-driven Kafka-compatible producer, idempotent consumer, and DLQ routing (W5 / SPEC-014).

Patterns implemented:
- Key-partitioned `EventEnvelope` (Kafka topic / partition-key / version / payload).
- At-least-once delivery + idempotent consumer backed by a SQLite `processed_events` table.
- Per-key monotonic version guard so stale out-of-order updates never overwrite newer state.
- Dead-Letter Topic (`<topic>.dlq`) routing for poison/malformed messages so consumption never stalls.
- Atomic in-memory `CatalogCache` refreshed by `stock.changed` and `product.updated` events.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CATALOG_TOPIC = "catalog.events"
CATALOG_DLQ_TOPIC = "catalog.events.dlq"
APPOINTMENTS_EVENTS_TOPIC = "appointments.events"


@dataclass(frozen=True)
class EventEnvelope:
    event_id: str
    event_type: str
    key: str
    version: int
    payload: dict[str, Any]
    ts: float = 0.0

    def to_json(self) -> str:
        return json.dumps(
            {
                "event_id": self.event_id,
                "event_type": self.event_type,
                "key": self.key,
                "version": self.version,
                "payload": self.payload,
                "ts": self.ts or round(time.time(), 3),
            },
            ensure_ascii=False,
        )

    @classmethod
    def from_json(cls, raw: str) -> "EventEnvelope":
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("event payload must be a JSON object")
        for req in ("event_id", "event_type", "key", "version", "payload"):
            if req not in data:
                raise ValueError(f"missing required field: {req}")
        if not isinstance(data["event_id"], str) or not data["event_id"].strip():
            raise ValueError("event_id must be a non-empty string")
        if not isinstance(data["key"], str) or not data["key"].strip():
            raise ValueError("key must be a non-empty string")
        if not isinstance(data["version"], int) or data["version"] < 1:
            raise ValueError("version must be a positive integer")
        if not isinstance(data["payload"], dict):
            raise ValueError("payload must be a dict")
        return cls(
            event_id=data["event_id"].strip(),
            event_type=str(data["event_type"]).strip(),
            key=data["key"].strip(),
            version=data["version"],
            payload=data["payload"],
            ts=float(data.get("ts") or 0.0),
        )


class InMemoryKafkaBroker:
    """Deterministic key-partitioned Kafka-compatible broker for zero-dependency offline tests."""

    def __init__(self, num_partitions: int = 4) -> None:
        self.num_partitions = num_partitions
        self._lock = threading.RLock()
        self._topics: dict[str, list[tuple[int, str, str]]] = defaultdict(list)  # topic -> [(partition, key, raw)]
        self._offsets: dict[tuple[str, str], int] = defaultdict(int)  # (group, topic) -> next_offset

    def partition_for(self, key: str) -> int:
        return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) % self.num_partitions

    def publish(self, topic: str, key: str, raw_value: str) -> int:
        part = self.partition_for(key)
        with self._lock:
            self._topics[topic].append((part, key, raw_value))
        return part

    def poll(self, topic: str, group_id: str = "advisor-consumer") -> list[tuple[int, str, str]]:
        with self._lock:
            records = self._topics[topic]
            cursor = self._offsets[(group_id, topic)]
            batch = records[cursor:]
            self._offsets[(group_id, topic)] = len(records)
            return list(batch)

    def messages(self, topic: str) -> list[tuple[int, str, str]]:
        with self._lock:
            return list(self._topics[topic])


class ProcessedEventStore:
    """SQLite deduplication + per-key monotonic version store for idempotent at-least-once consumers."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_events (
                    event_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    entity_key TEXT NOT NULL,
                    processed_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS key_versions (
                    entity_key TEXT PRIMARY KEY,
                    last_version INTEGER NOT NULL
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self._db_path), check_same_thread=False)

    def is_processed(self, event_id: str) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM processed_events WHERE event_id = ?", (event_id,)).fetchone()
            return row is not None

    def last_version(self, entity_key: str) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT last_version FROM key_versions WHERE entity_key = ?", (entity_key,)
            ).fetchone()
            return int(row[0]) if row else 0

    def mark_processed(self, event_id: str, topic: str, entity_key: str, version: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO processed_events (event_id, topic, entity_key, processed_at) VALUES (?, ?, ?, ?)",
                (event_id, topic, entity_key, time.time()),
            )
            conn.execute(
                """
                INSERT INTO key_versions (entity_key, last_version) VALUES (?, ?)
                ON CONFLICT(entity_key) DO UPDATE SET last_version = MAX(last_version, excluded.last_version)
                """,
                (entity_key, version),
            )


class CatalogCache:
    """Thread-safe in-memory serving snapshot refreshed by `stock.changed` and `product.updated` events."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._products: dict[str, dict[str, Any]] = {}
        self._stock: dict[tuple[str, str], int] = {}
        self.refresh_count = 0

    def apply_product_updated(self, payload: dict[str, Any]) -> None:
        sku = str(payload.get("sku") or "").strip()
        if not sku:
            raise ValueError("product.updated requires 'sku'")
        with self._lock:
            self._products[sku] = {**self._products.get(sku, {}), **payload}
            self.refresh_count += 1

    def apply_stock_changed(self, payload: dict[str, Any]) -> None:
        sku = str(payload.get("sku") or "").strip()
        store = str(payload.get("store") or "").strip()
        if not sku or not store or "quantity" not in payload:
            raise ValueError("stock.changed requires 'sku', 'store', and 'quantity'")
        qty = int(payload["quantity"])
        if qty < 0:
            raise ValueError("stock quantity cannot be negative")
        with self._lock:
            self._stock[(sku, store)] = qty
            self.refresh_count += 1

    def get_product(self, sku: str) -> dict[str, Any] | None:
        with self._lock:
            p = self._products.get(sku)
            return dict(p) if p is not None else None

    def get_stock(self, sku: str, store: str) -> int | None:
        with self._lock:
            return self._stock.get((sku, store))


@dataclass
class ConsumeStats:
    processed: int = 0
    duplicates: int = 0
    stale_ignored: int = 0
    dlq_routed: int = 0


class CatalogEventConsumer:
    """Idempotent consumer with per-key version ordering and DLQ routing."""

    def __init__(
        self,
        broker: InMemoryKafkaBroker,
        dedup_store: ProcessedEventStore,
        cache: CatalogCache,
        *,
        topic: str = CATALOG_TOPIC,
        dlq_topic: str = CATALOG_DLQ_TOPIC,
        group_id: str = "advisor-catalog-consumer",
    ) -> None:
        self.broker = broker
        self.dedup_store = dedup_store
        self.cache = cache
        self.topic = topic
        self.dlq_topic = dlq_topic
        self.group_id = group_id

    def _send_dlq(self, key: str, raw: str, reason: str) -> None:
        dlq_record = json.dumps(
            {
                "source_topic": self.topic,
                "key": key,
                "error_reason": reason,
                "raw_message": raw,
                "ts": round(time.time(), 3),
            },
            ensure_ascii=False,
        )
        self.broker.publish(self.dlq_topic, key or "poison", dlq_record)

    def process_batch(self) -> ConsumeStats:
        stats = ConsumeStats()
        for _partition, key, raw in self.broker.poll(self.topic, group_id=self.group_id):
            try:
                env = EventEnvelope.from_json(raw)
            except Exception as exc:  # noqa: BLE001 - poison message goes to DLQ
                self._send_dlq(key, raw, f"deserialization_error: {exc}")
                stats.dlq_routed += 1
                continue

            if self.dedup_store.is_processed(env.event_id):
                stats.duplicates += 1
                continue

            if env.version <= self.dedup_store.last_version(env.key):
                # Record as processed so re-delivery doesn't re-evaluate, but do not overwrite newer state
                self.dedup_store.mark_processed(env.event_id, self.topic, env.key, self.dedup_store.last_version(env.key))
                stats.stale_ignored += 1
                continue

            try:
                if env.event_type == "product.updated":
                    self.cache.apply_product_updated(env.payload)
                elif env.event_type == "stock.changed":
                    self.cache.apply_stock_changed(env.payload)
                else:
                    raise ValueError(f"unsupported event_type: {env.event_type}")
            except Exception as exc:  # noqa: BLE001 - handler failure routes to DLQ
                self._send_dlq(env.key, raw, f"handler_error: {exc}")
                stats.dlq_routed += 1
                continue

            self.dedup_store.mark_processed(env.event_id, self.topic, env.key, env.version)
            stats.processed += 1

        return stats


def publish_appointment_confirmed(
    broker: InMemoryKafkaBroker,
    *,
    appointment_id: str,
    slot_id: str,
    store: str,
    customer_id: str,
    topic_label: str,
    idempotency_key: str,
) -> tuple[int, EventEnvelope]:
    """Produce a key-partitioned `appointment.confirmed` event onto `appointments.events`."""
    env = EventEnvelope(
        event_id=f"evt-{idempotency_key}",
        event_type="appointment.confirmed",
        key=store,
        version=1,
        payload={
            "appointment_id": appointment_id,
            "slot_id": slot_id,
            "store": store,
            "customer_id": customer_id,
            "topic": topic_label,
            "idempotency_key": idempotency_key,
        },
        ts=round(time.time(), 3),
    )
    part = broker.publish(APPOINTMENTS_EVENTS_TOPIC, env.key, env.to_json())
    return part, env
