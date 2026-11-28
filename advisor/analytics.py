"""Safe read-only BigQuery analytics tools (W4 / SPEC-013).

Security & cost invariants:
- Static allowlisted SQL templates only (zero dynamic SQL construction or free-form LLM SQL).
- Closed allowlist validation on `skin_type`, plus hard bounds on `days` (1..90) and `limit` (1..20).
- All query inputs bound via BigQuery `ScalarQueryParameter`.
- Hard `maximum_bytes_billed` cap (default 10 MB) and query timeout enforced on `QueryJobConfig`.
- Production runtime must run under a dedicated read-only service account:
  `roles/bigquery.jobUser` + dataset-level `roles/bigquery.dataViewer` on public tables only.
"""
from __future__ import annotations

import os
from typing import Any

from google.cloud import bigquery

ALLOWED_SKIN_TYPES = frozenset({"dry", "oily", "sensitive", "combination", "normal"})
BQ_DATASET = os.getenv("BQ_DATASET", "beauty_rag")
BQ_MAX_BYTES_BILLED = int(os.getenv("BQ_MAX_BYTES_BILLED", str(10 * 1024 * 1024)))  # 10 MB cap
BQ_ANALYTICS_TIMEOUT_S = float(os.getenv("BQ_ANALYTICS_TIMEOUT_S", "5.0"))

# Static allowlisted SQL template: dataset identifier is config-owned, never user input;
# every user-supplied value is bound via BigQuery named parameters (@skin_type, @days, @limit).
_TOP_PRODUCTS_SQL_TEMPLATE = """
SELECT
  sku,
  name,
  brand,
  price_eur,
  SUM(units_sold) AS total_units
FROM `{dataset}.product_sales_public`
WHERE skin_type = @skin_type
  AND sale_date >= DATE_SUB(CURRENT_DATE(), INTERVAL @days DAY)
GROUP BY sku, name, brand, price_eur
ORDER BY total_units DESC
LIMIT @limit
""".strip()


def _build_query_config(
    skin_type: str,
    days: int,
    limit: int,
    max_bytes_billed: int,
) -> bigquery.QueryJobConfig:
    return bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("skin_type", "STRING", skin_type),
            bigquery.ScalarQueryParameter("days", "INT64", days),
            bigquery.ScalarQueryParameter("limit", "INT64", limit),
        ],
        maximum_bytes_billed=max_bytes_billed,
        use_legacy_sql=False,
    )


def top_products_by_skin_type(
    skin_type: str,
    days: int = 30,
    limit: int = 5,
    *,
    client: Any = None,
    max_bytes_billed: int | None = None,
) -> dict[str, Any]:
    """Return top-selling public products for a given skin type over the last `days` days.

    Args:
        skin_type: Closed enum: "dry", "oily", "sensitive", "combination", or "normal".
        days: Lookback window in days (1 to 90).
        limit: Maximum number of products returned (1 to 20).
    Returns:
        {"status": "ok", "skin_type", "days", "items": [...], "bytes_billed_cap": int}
        or {"status": "error"|"unavailable", "error_type": str, "message": str}.
    """
    clean_skin = (skin_type or "").strip().lower()
    if clean_skin not in ALLOWED_SKIN_TYPES:
        return {
            "status": "error",
            "error_type": "invalid_parameter",
            "message": f"Invalid skin_type. Allowed values: {sorted(ALLOWED_SKIN_TYPES)}.",
        }
    try:
        days_int = int(days)
        limit_int = int(limit)
    except (TypeError, ValueError):
        return {
            "status": "error",
            "error_type": "invalid_parameter",
            "message": "days and limit must be integers.",
        }
    if not (1 <= days_int <= 90):
        return {
            "status": "error",
            "error_type": "invalid_parameter",
            "message": "days must be between 1 and 90.",
        }
    if not (1 <= limit_int <= 20):
        return {
            "status": "error",
            "error_type": "invalid_parameter",
            "message": "limit must be between 1 and 20.",
        }

    cap = int(max_bytes_billed if max_bytes_billed is not None else BQ_MAX_BYTES_BILLED)
    if cap <= 0:
        return {
            "status": "error",
            "error_type": "invalid_parameter",
            "message": "max_bytes_billed must be positive.",
        }

    sql = _TOP_PRODUCTS_SQL_TEMPLATE.format(dataset=BQ_DATASET)
    job_config = _build_query_config(clean_skin, days_int, limit_int, cap)

    try:
        bq_client = client if client is not None else bigquery.Client()
        job = bq_client.query(sql, job_config=job_config)
        rows = job.result(timeout=BQ_ANALYTICS_TIMEOUT_S)
        items = [
            {
                "sku": r["sku"],
                "name": r["name"],
                "brand": r["brand"],
                "price_eur": float(r["price_eur"]),
                "total_units": int(r["total_units"]),
            }
            for r in rows
        ]
        return {
            "status": "ok",
            "skin_type": clean_skin,
            "days": days_int,
            "count": len(items),
            "bytes_billed_cap": cap,
            "items": items,
        }
    except Exception as exc:  # noqa: BLE001 - never crash the ADK runner with raw BQ exceptions
        msg = str(exc)
        if "bytes billed" in msg.lower() or "maximum_bytes_billed" in msg.lower():
            return {
                "status": "error",
                "error_type": "bytes_limit_exceeded",
                "message": "Analytics query exceeded the configured BigQuery bytes-billed safety cap.",
            }
        return {
            "status": "unavailable",
            "error_type": "upstream_error",
            "message": "Analytics service is temporarily unavailable.",
        }
