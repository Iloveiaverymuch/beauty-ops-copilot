"""ADK 2.13.0 OpenAPIToolset integration for the retail stock/delivery/BFF API (W3 / SPEC-012).

Generates ADK `RestApiTool` instances directly from the FastAPI OpenAPI schema with an
explicit read-only `tool_filter` so admin (`/admin/fault`) and write (`/refunds`,
`/appointments/*`) endpoints are never exposed as raw unguarded LLM tools.
"""
from __future__ import annotations

import copy
import os
from typing import Any, Callable

from google.adk.tools.openapi_tool import OpenAPIToolset

RETAIL_API = os.getenv("RETAIL_API_URL", "http://127.0.0.1:8090")

# Strict read-only allowlist: admin/fault toggles and write endpoints are intentionally excluded.
READ_ONLY_OPERATIONS: tuple[str, ...] = (
    "get_stores",
    "get_stock",
    "get_delivery",
    "get_product_fulfillment",
)


def export_retail_openapi_spec(base_url: str | None = None) -> dict[str, Any]:
    """Export the OpenAPI schema from `mock_api.stock_api` with an explicit server URL."""
    from mock_api.stock_api import app as retail_app

    spec = copy.deepcopy(retail_app.openapi())
    spec["servers"] = [{"url": (base_url or RETAIL_API).rstrip("/")}]
    return spec


def build_retail_openapi_toolset(
    *,
    base_url: str | None = None,
    tool_filter: list[str] | tuple[str, ...] | None = None,
    tool_name_prefix: str = "retail_",
    httpx_client_factory: Callable[..., Any] | None = None,
) -> OpenAPIToolset:
    """Build an ADK OpenAPIToolset restricted to allowlisted read-only retail operations.

    Notes on ADK 2.13.0:
    - `allow_private_network_access=True` is required for localhost / internal VPC services
      because ADK blocks private IPs by default as SSRF protection.
    - `httpx_client_factory` enables zero-socket offline contract tests using ASGITransport.
    """
    spec = export_retail_openapi_spec(base_url=base_url)
    allowed = list(tool_filter) if tool_filter is not None else list(READ_ONLY_OPERATIONS)
    kwargs: dict[str, Any] = {
        "spec_dict": spec,
        "tool_filter": allowed,
        "tool_name_prefix": tool_name_prefix,
        "allow_private_network_access": True,
    }
    if httpx_client_factory is not None:
        kwargs["httpx_client_factory"] = httpx_client_factory
    return OpenAPIToolset(**kwargs)
