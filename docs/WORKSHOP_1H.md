# 1-Hour Hands-On Workshop: Building Safe Production Agents with Google ADK 2.13

**Audience:** Backend, Data, and Full-Stack engineers onboarding as internal **ADK Referents**.  
**Goal:** In 60 minutes, every participant runs an offline ADK agent, adds a safe stateful tool with HITL & idempotency, writes a regression test + offline eval, and passes `verify.py` with zero cloud credentials.  
**Prerequisites:** Python `>= 3.12`, `uv` installed, repo cloned (`uv sync --frozen`).

---

## Schedule (60 Minutes)

| Time | Block | Format | Output |
|---|---|---|---|
| `00–10 min` | **1. Mental Model & Architecture Tour** | Slides / Live walkthrough | Understand `App` → `Runner` → `SessionService`, callbacks vs plugins, `user:` vs auth |
| `10–20 min` | **2. Run the Starter Template Offline** | Hands-on | Copy `templates/starter-agent/` and run `uv run python templates/starter-agent/verify.py` green |
| `20–35 min` | **3. Exercise 1 — Add a Safe Read Tool** | Hands-on | Add a typed, bounded, state-scoped tool + unit test |
| `35–50 min` | **4. Exercise 2 — Guard a Write Tool (HITL + Idempotency)** | Hands-on | Wrap a write tool with `require_confirmation=True` + `Idempotency-Key` + fake-LLM HITL test |
| `50–60 min` | **5. Exercise 3 — Break & Fix the Offline Eval Gate** | Hands-on + Debrief | Inject a regression, watch `verify.py` fail non-zero, fix it, Q&A |

---

## Exercise 1 (15 min): Add a Safe Read Tool with State-Injected Identity

**Task:** In `templates/starter-agent/agent.py`, inspect `check_order_status(order_id, tool_context)`:
1. Verify `user_id` is **not** in the function signature (anti-IDOR).
2. Add a closed format check: `order_id` must match `^ORD-\d{4}$`, otherwise return `{"status": "error", "error_type": "invalid_order_id", "message": "..."}` (never raise!).
3. Add a unit test in `templates/starter-agent/test_agent.py` proving:
   - Invalid `order_id` returns `error_type == "invalid_order_id"`.
   - Missing `user:id` in `tool_context.state` returns `error_type == "missing_user_context"`.

**Solution snippet:**
```python
import re

if not re.fullmatch(r"ORD-\d{4}", (order_id or "").strip()):
    return {
        "status": "error",
        "error_type": "invalid_order_id",
        "message": "Order ID must match ORD-1234.",
    }
```

---

## Exercise 2 (15 min): Protect a Write Tool with HITL & Idempotency

**Task:** Add a `cancel_order(order_id: str, tool_context: ToolContext) -> dict` tool to `templates/starter-agent/agent.py`:
1. Wrap it in `FunctionTool(func=cancel_order, require_confirmation=True)`.
2. Derive `idempotency_key = sha256(f"{user_id}|{order_id}")[:16]` and track processed keys in a dict so calling twice executes the cancellation **once** (`duplicate=True` on second call).
3. Test with `InMemoryRunner` + `_FakeLlm` that:
   - `confirmed=False` executes **0** cancellations.
   - `confirmed=True` executes **1** cancellation.

**Reference Solution:** See `advisor/appointments.py` and `tests/test_appointments.py` (`test_hitl_confirmation_refused_writes_nothing_and_approved_writes_once`).

---

## Exercise 3 (10 min): Prove the Offline Eval Gate Blocks Regressions

**Task:**
1. Run `uv run python templates/starter-agent/verify.py` → confirm exit code `0`.
2. Intentionally break `check_order_status` so it leaks another customer's order when `user:id` mismatches.
3. Re-run `uv run python templates/starter-agent/verify.py` → observe **non-zero exit code `1`** catching the IDOR regression in `< 2s` with zero cloud cost.
4. Revert the bug and re-verify green.

---

## Debrief Takeaway (5 Rules Every ADK Referent Enforces)
1. **Spec before code** (`docs/specs/TEMPLATE.md`).
2. **Identity from auth/state**, never from LLM arguments.
3. **Writes = HITL + `Idempotency-Key`**, retries = transient errors only (`429/5xx/timeout`).
4. **Offline CI gate first** (`verify.py` exits non-zero on failure), live Vertex AI eval second.
5. **Honest telemetry**: `OTEL_TRACES_SAMPLER=always_on`, `NO_CONTENT`, `"unknown"` cost when unpriced.
