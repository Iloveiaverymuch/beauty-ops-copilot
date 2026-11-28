# SPEC-014: Event-Driven Integration with Kafka / Redpanda (W5)

## 1. Problem Statement & Motivation
- **Context**: Real-time catalog/stock freshness (`advisor/events.py`), W2 appointment event producer (`advisor/appointments.py`), and local Docker stack (`docker-compose.yml`).
- **Root Cause / Limitation**:
  - In-memory serving caches stay stale until process restart (Handover P1 freshness gap).
  - Domain events (`appointment.confirmed`) need a Kafka-compatible topic/key/DLQ contract with at-least-once idempotent consumption.

## 2. Current Behavior vs. Proposed Behavior
- **Current Behavior**: No Kafka/Redpanda broker config, no processed-event deduplication table, no per-key ordering guard, and no DLQ routing.
- **Proposed Behavior**:
  1. **Redpanda (Kafka API) in `docker-compose.yml`**: local single-node Kafka-compatible broker on `localhost:19092`.
  2. **Event Streaming Module (`advisor/events.py`)**:
     - `EventEnvelope(event_id, event_type, key, version, payload, ts)` serialized as JSON.
     - `InMemoryKafkaBroker`: key-partitioned Kafka-compatible broker for zero-dependency offline tests (`publish`, `poll`, `dlq` inspection).
     - `ProcessedEventStore`: SQLite-backed `processed_events(event_id PRIMARY KEY, topic, entity_key, processed_at)` + `key_versions(entity_key PRIMARY KEY, last_version)`.
     - `CatalogEventConsumer`:
       - Handles `stock.changed` and `product.updated` on `catalog.events`, refreshing an atomic in-memory serving snapshot (`CatalogCache`).
       - Strictly idempotent: replaying the same `event_id` twice changes nothing.
       - Per-key monotonic version ordering: ignores stale events (`version <= last_version[key]`).
       - Dead-Letter Topic (`catalog.events.dlq`): routes malformed JSON, schema-invalid messages, or handler exceptions to DLQ without stalling subsequent valid events.
     - `publish_appointment_confirmed(...)`: produces key-partitioned `appointment.confirmed` events to `appointments.events`.
  3. **ADR**: `docs/ADR-005-kafka-and-pubsub.md` mapping Kafka/Redpanda concepts to GCP Cloud Pub/Sub.

## 3. Interfaces & Contracts
- **Topics**: `catalog.events`, `catalog.events.dlq`, `appointments.events`.
- **Envelope**: `{"event_id": str, "event_type": str, "key": str, "version": int, "payload": dict, "ts": float}`.
- **Consumer Result**: `ConsumeStats(processed, duplicates, stale_ignored, dlq_routed)`.

## 4. Failure Modes & Edge Cases
- Duplicate delivery (at-least-once replay of same `event_id`) → no-op (`duplicates += 1`), cache unchanged.
- Out-of-order stale event (`version < last_version` for same key) → ignored (`stale_ignored += 1`), newer state preserved.
- Poison message (corrupt JSON, missing `event_id`/`key`, or runtime exception in handler) → routed to `<topic>.dlq` with error metadata; consumer continues processing subsequent valid messages.

## 5. Verification & Acceptance Criteria
- [ ] `tests/test_kafka_events.py` proves:
  - Replaying the same `stock.changed` / `product.updated` event twice changes nothing (`processed == 1`, `duplicates == 1`).
  - `product.updated` / `stock.changed` refreshes the serving snapshot; stale lower-version event is ignored.
  - Poison messages go to `<topic>.dlq` without blocking subsequent valid events.
  - `appointment.confirmed` producer emits key-partitioned events.
- [ ] `docs/ADR-005-kafka-and-pubsub.md` written (self-contained).
- [ ] `uv run scripts/verify.py` passes + `docs/PROJECT_HANDOVER.md` + `docs/learning/W05-kafka-events-and-pubsub.md` updated.

## 6. Rollback & Migration Plan
- Purely additive module (`advisor/events.py`) and additive Redpanda service in `docker-compose.yml`.
