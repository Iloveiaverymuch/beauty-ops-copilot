# ADR-005: Event-Driven Integration — Kafka / Redpanda vs. GCP Cloud Pub/Sub

Status: accepted · Date: 2026-11-28 · Spec: `docs/specs/SPEC-014-kafka-event-driven-integration.md`

Each decision: context → decision → alternatives compared → consequences / when to revisit.

---

## 1. Context
Enterprise retail ecosystems stream real-time inventory (`stock.changed`), catalog (`product.updated`), and booking (`appointment.confirmed`) events across microservices. Our agent backend must consume catalog/stock updates to keep serving caches fresh (closing Handover P1 freshness) and emit domain events without tight synchronous coupling.

## 2. Decision
- Use **Kafka-compatible event contracts** (`advisor/events.py` + local **Redpanda** in `docker-compose.yml`): key-partitioned envelopes, at-least-once delivery, **SQLite/Cloud SQL processed-event deduplication table**, per-key version ordering, and explicit **Dead-Letter Topics (`<topic>.dlq`)**.
- Keep the application logic transport-agnostic so the exact same idempotent consumer & envelope contract works over **Kafka / Managed Service for Apache Kafka** (when integrating with an existing retail Kafka backbone) or **GCP Cloud Pub/Sub** (for GCP-native serverless fan-out).

## 3. Concept Mapping: Kafka / Redpanda ↔ GCP Cloud Pub/Sub

| Concept | Kafka / Redpanda | GCP Cloud Pub/Sub | Operational Implication |
|---|---|---|---|
| **Stream** | Topic (split into $N$ partitions) | Topic (auto-scaled, no partition sizing) | Pub/Sub removes partition rebalancing ops |
| **Consumer scaling** | Consumer Group (max 1 active consumer per partition) | Subscription (Push to Cloud Run or Pull) | Pub/Sub Push integrates natively with Cloud Run scale-to-zero |
| **Ordering** | Strict per partition (derived from message `key`) | Optional **Ordering Keys** (regional endpoint, per-key FIFO) | Ordering keys add slight latency and pause a key on nack |
| **Delivery semantics** | At-least-once (or EOS within Kafka transactions) | At-least-once (optional Exactly-Once Delivery on Pull) | **Always make consumers idempotent** (`processed_events` table) |
| **Replay / Retention** | Log retention (days/forever) + Log Compaction (latest state per key) | Retention up to 31 days + `seek` to timestamp/snapshot; **no log compaction** | Kafka wins for event sourcing, long replay, and compacted state topics |
| **Poison messages** | Application-routed Dead-Letter Topic (`<topic>.dlq`) | Native **Dead-Letter Topic** after `max_delivery_attempts` | Never let a poison message block a partition/ordering key |

## 4. When to Choose Which on GCP
- **Choose Kafka / Confluent / GCP Managed Kafka** when:
  - The retailer already runs an enterprise Kafka event mesh (`stock.changed`, `product.updated`, orders).
  - You need **log compaction**, high-throughput stream processing (Flink/Kafka Streams), or multi-week offset replay.
- **Choose Cloud Pub/Sub** when:
  - You are building GCP-native serverless microservices on **Cloud Run** (Push subscriptions with OIDC auth, zero broker ops, scale-to-zero).
  - Simple work-queue / async fan-out (like `claims-decisions` -> Cloud Run worker) without needing log compaction.

## 5. Consequences
- Replaying the same `event_id` twice is guaranteed safe (`processed_events` primary key check).
- Stale out-of-order updates for the same key cannot overwrite newer catalog/stock state (`version <= last_version`).
- Poison messages are isolated in `<topic>.dlq` with diagnostic metadata for alerting and replay after fixing the bug.
