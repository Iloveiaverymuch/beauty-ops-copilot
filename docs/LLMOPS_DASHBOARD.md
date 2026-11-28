# LLMOps Dashboard, BigQuery KPI Table & Alerting (W7)

## 1. BigQuery KPI Table DDL (`llmops_turn_kpis`)

Partitioned by day and clustered by `engine` to keep Looker Studio / Cloud Monitoring queries fast and cheap:

```sql
CREATE TABLE IF NOT EXISTS `beauty_rag.llmops_turn_kpis` (
  ts TIMESTAMP NOT NULL,
  thread_id STRING NOT NULL,
  turn_id STRING NOT NULL,
  engine STRING NOT NULL,
  latency_ms INT64 NOT NULL,
  ttft_ms INT64,
  tokens_in INT64 NOT NULL,
  tokens_out INT64 NOT NULL,
  tokens_thinking INT64 NOT NULL,
  cost_eur FLOAT64,            -- NULL when cost_status = 'unknown' (never misleadingly 0.0)
  cost_status STRING NOT NULL, -- 'estimated' | 'unknown'
  tool_count INT64 NOT NULL,
  tool_error BOOL NOT NULL,
  escalated BOOL NOT NULL,
  failed BOOL NOT NULL
)
PARTITION BY DATE(ts)
CLUSTER BY engine;
```

## 2. Looker Studio / Cloud Monitoring Queries

### A. Hourly p50 / p95 Latency, Error Rate & Escalation Rate
```sql
SELECT
  TIMESTAMP_TRUNC(ts, HOUR) AS hour_bucket,
  engine,
  COUNT(*) AS turns,
  APPROX_QUANTILES(latency_ms, 100)[OFFSET(50)] AS p50_ms,
  APPROX_QUANTILES(latency_ms, 100)[OFFSET(95)] AS p95_ms,
  SAFE_DIVIDE(COUNTIF(failed), COUNT(*)) AS error_rate,
  SAFE_DIVIDE(COUNTIF(escalated), COUNT(*)) AS escalation_rate,
  COUNTIF(tool_error) AS tool_errors
FROM `beauty_rag.llmops_turn_kpis`
WHERE ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
GROUP BY 1, 2
ORDER BY 1 DESC;
```

### B. Daily Cost per Conversation (Honest Handling of `unknown`)
```sql
SELECT
  DATE(ts) AS day,
  engine,
  COUNT(DISTINCT thread_id) AS conversations,
  COUNTIF(cost_status = 'unknown') AS turns_with_unknown_cost,
  CASE
    WHEN COUNTIF(cost_status = 'unknown') > 0 THEN NULL
    ELSE SAFE_DIVIDE(SUM(cost_eur), COUNT(DISTINCT thread_id))
  END AS avg_cost_per_conversation_eur
FROM `beauty_rag.llmops_turn_kpis`
WHERE ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY 1, 2
ORDER BY 1 DESC;
```

## 3. Alert Thresholds (`backend/llmops.py` `AlertThresholds`)

| Metric | Severity | Threshold | Action |
|---|---|---|---|
| `error_rate` | Critical | `> 5%` over 5 min | Page on-call; inspect Cloud Trace `chat.turn` error spans |
| `p95_ms` | Warning | `> 10,000 ms` over 15 min | Check Vertex `eu` tail latency & downstream retail circuit breaker |
| `avg_cost_per_conversation` | Warning | `> €0.10` (when priced) | Inspect `tokens_in` / `tokens_thinking` drift & compaction hook |

## 4. Feedback-to-Golden-Case Loop
Thumbs-down turns (`rating = "down"`) are exported via `backend.llmops.export_thumbs_down_candidates(...)`, which strips emails, phone numbers, and order/claim/customer IDs before human review and promotion into `evals/adk/beauty_advisor.evalset.json`.
