"""Offline unit and fake-LLM Runner tests for templates/starter-agent/."""
from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

from agent import build_starter_app, check_order_status


def test_owner_can_read_own_order_and_temp_state_recorded():
    ctx = SimpleNamespace(state={"user:id": "cust-alice"})
    res = check_order_status("ORD-1001", tool_context=ctx)
    assert res["status"] == "ok" and res["order_status"] == "shipped"
    assert ctx.state["temp:last_order_lookup"] == "ORD-1001"


def test_cross_customer_idor_and_invalid_format_rejected():
    assert "user_id" not in inspect.signature(check_order_status).parameters
    bob = SimpleNamespace(state={"user:id": "cust-bob"})
    assert check_order_status("ORD-1001", tool_context=bob)["status"] == "forbidden"
    assert check_order_status("BAD-1", tool_context=bob)["error_type"] == "invalid_order_id"
    assert check_order_status("ORD-1001", tool_context=SimpleNamespace(state={}))["error_type"] == "missing_user_context"


def test_fake_llm_runner_executes_tool_offline():
    class _FakeLlm(BaseLlm):
        model: str = "fake-starter"

        async def generate_content_async(self, llm_request, stream=False) -> AsyncGenerator[LlmResponse, None]:
            if any(p.function_response for p in (llm_request.contents[-1].parts or [])):
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="Order ORD-1001 is shipped.")]))
            else:
                yield LlmResponse(content=types.Content(role="model", parts=[
                    types.Part(function_call=types.FunctionCall(name="check_order_status", args={"order_id": "ORD-1001"}))
                ]))

    runner = InMemoryRunner(app=build_starter_app(model=_FakeLlm()))

    async def run():
        await runner.session_service.create_session(
            app_name="starter_agent_app", user_id="cust-alice", session_id="s1", state={"user:id": "cust-alice"}
        )
        texts = []
        async for ev in runner.run_async(
            user_id="cust-alice",
            session_id="s1",
            new_message=types.Content(role="user", parts=[types.Part(text="Where is ORD-1001?")]),
        ):
            if ev.content and ev.content.parts:
                texts.extend(p.text for p in ev.content.parts if p.text)
        return " ".join(texts)

    out = asyncio.run(run())
    assert "ORD-1001" in out and "shipped" in out
