# W5 — Event-Driven Integration with Kafka / Redpanda & Pub/Sub Mapping

## Problem
Polling or waiting for container restarts leaves serving caches stale when product prices or store stock change. Conversely, naive event consumers break under at-least-once redelivery, out-of-order updates, or malformed poison messages that stall an entire partition.

## Mental Model (One Line)
Assume at-least-once delivery: deduplicate with a persistent `processed_events` table, guard per-key state with monotonic versions, and route poison messages to a Dead-Letter Topic so the stream never blocks.

## How It Fails
- **No deduplication**: A consumer restarts before committing its offset; Kafka redelivers the batch and double-applies side effects.
- **No per-key ordering / version check**: An older `stock.changed` event (v1) arrives after v2 and overwrites live inventory with stale numbers.
- **No DLQ**: One corrupt JSON message crashes the consumer loop forever ("poison pill"), freezing freshness for every SKU on that partition.

## How It Is Measured
- `tests/test_kafka_events.py` proves:
  1. Replaying the same `event_id` twice is a strict no-op (`processed == 1`, `duplicates == 1`, `refresh_count == 1`).
  2. `stock.changed` and `product.updated` refresh `CatalogCache` immediately; a stale lower-version event for the same key is ignored.
  3. Malformed JSON and invalid payloads route to `catalog.events.dlq` while subsequent valid events still process cleanly.
  4. `publish_appointment_confirmed` produces key-partitioned envelopes onto `appointments.events`.

## Where It Lives in the Code
- Event streaming, dedup store, consumer & DLQ: `advisor/events.py`
- Local Redpanda (Kafka API) compose service: `docker-compose.yml`
- Kafka vs GCP Cloud Pub/Sub ADR: `docs/ADR-005-kafka-and-pubsub.md`
- Spec & tests: `docs/specs/SPEC-014-kafka-event-driven-integration.md`, `tests/test_kafka_events.py`
