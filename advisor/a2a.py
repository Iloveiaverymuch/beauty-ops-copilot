"""Google Agent2Agent (A2A) Protocol integration (W8 / SPEC-017).

Exposes the Beauty Ops Advisor as an interoperable A2A service (`/.well-known/agent.json`
discovery + authenticated JSON-RPC 2.0 `POST /a2a/tasks/send`) and provides an A2A client
(`call_lea_over_a2a`) so Operations Copilot or remote agents in any language (Python,
TypeScript, Java, Go) can discover and invoke Léa's capabilities cleanly.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx


@dataclass(frozen=True)
class A2ACapability:
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


@dataclass(frozen=True)
class AgentCard:
    """Standardized Agent Card for Agent-to-Agent (A2A) discovery and invocation."""
    agent_id: str
    name: str
    version: str
    description: str
    framework: str = "google-adk-2.13"
    auth_schemes: list[str] = field(default_factory=lambda: ["google_oauth2", "cloud_run_s2s"])
    input_modes: list[str] = field(default_factory=lambda: ["text/plain", "application/json", "multipart/form-data"])
    output_modes: list[str] = field(default_factory=lambda: ["text/event-stream", "application/json", "application/pdf"])
    capabilities: list[A2ACapability] = field(default_factory=list)
    endpoint_url: str = "http://127.0.0.1:8000/a2a/tasks/send"


def get_advisor_agent_card() -> AgentCard:
    """Generates the A2A AgentCard for the customer-facing advisor."""
    return AgentCard(
        agent_id="retail-advisor-lea-v1",
        name="Léa - Conseillère Retail & Devis",
        version="1.0.0",
        description="Conseillère client experte: RAG agentique sourcé, calcul déterministe de devis, génération de PDF et réclamations avec garde-fous.",
        capabilities=[
            A2ACapability(
                name="grounded_knowledge_search",
                description="Recherche dans la base de connaissances documentaire avec citations exactes.",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                output_schema={"type": "object", "properties": {"answer": {"type": "string"}, "citations": {"type": "array"}}},
            ),
            A2ACapability(
                name="deterministic_quote_generation",
                description="Calcul de quantité et génération d'un devis officiel au format PDF.",
                input_schema={
                    "type": "object",
                    "properties": {"sku": {"type": "string"}, "days": {"type": "integer"}},
                    "required": ["sku", "days"],
                },
                output_schema={"type": "object", "properties": {"units": {"type": "integer"}, "total_eur": {"type": "number"}}},
            ),
            A2ACapability(
                name="customer_claim_arbitration",
                description="Ouverture d'un dossier de réclamation client avec politique d'hygiène déterministe.",
                input_schema={"type": "object", "properties": {"order_id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["order_id"]},
                output_schema={"type": "object", "properties": {"claim_id": {"type": "string"}, "status": {"type": "string"}}},
            ),
        ],
    )


def to_a2a_dict() -> dict[str, Any]:
    """Serializes the AgentCard into A2A protocol JSON."""
    return asdict(get_advisor_agent_card())


def dispatch_a2a_task(task_id: str, capability: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Execute an allowlisted A2A capability on Léa and return a standardized A2A Task object."""
    if capability == "deterministic_quote_generation":
        from advisor.tools import estimate_quantity

        sku = str(arguments.get("sku") or "").strip()
        days = int(arguments.get("days") or 0)
        res = estimate_quantity(sku=sku, days=days)
        if res.get("status") != "ok":
            return {
                "id": task_id,
                "status": {"state": "failed", "message": res.get("message", "quote estimation failed")},
                "artifacts": [],
            }
        return {
            "id": task_id,
            "status": {"state": "completed"},
            "artifacts": [{"name": "quote_estimate", "parts": [{"type": "data", "data": res}]}],
        }

    return {
        "id": task_id,
        "status": {"state": "failed", "message": f"unsupported capability: {capability}"},
        "artifacts": [],
    }


def call_lea_over_a2a(
    capability: str,
    arguments: dict[str, Any],
    *,
    base_url: str = "http://127.0.0.1:8000",
    token: str,
    client: Any = None,
) -> dict[str, Any]:
    """A2A client used by Operations Copilot (or any remote agent) to discover and invoke Léa.

    1. Fetches `GET /.well-known/agent.json` to verify the remote AgentCard advertises `capability`.
    2. Sends a JSON-RPC 2.0 `tasks/send` request to `POST /a2a/tasks/send` with Bearer auth.
    """
    http = client if client is not None else httpx.Client(base_url=base_url.rstrip("/"), timeout=5.0)
    card_resp = http.get("/.well-known/agent.json")
    if card_resp.status_code != 200:
        return {"status": "error", "error_type": "discovery_failed", "http_status": card_resp.status_code}
    card = card_resp.json()
    advertised = {c["name"] for c in card.get("capabilities", [])}
    if capability not in advertised:
        return {
            "status": "error",
            "error_type": "capability_not_advertised",
            "message": f"Remote agent {card.get('agent_id')} does not advertise capability {capability!r}.",
        }

    task_id = f"task-{uuid.uuid4().hex[:12]}"
    rpc_body = {
        "jsonrpc": "2.0",
        "id": task_id,
        "method": "tasks/send",
        "params": {
            "id": task_id,
            "capability": capability,
            "arguments": arguments,
        },
    }
    resp = http.post(
        "/a2a/tasks/send",
        json=rpc_body,
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code != 200:
        return {"status": "error", "error_type": f"http_{resp.status_code}", "detail": resp.text[:200]}
    body = resp.json()
    return body.get("result", body)
