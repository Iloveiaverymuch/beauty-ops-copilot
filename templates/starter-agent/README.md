# ADK 2.13 Starter Agent Template

Copy this folder to bootstrap a new squad agent with safe defaults and a zero-cost offline verification gate.

## Quickstart (Zero Cloud Credentials)
```bash
uv run python templates/starter-agent/verify.py
```

## Included Files
- `agent.py`: minimal `LlmAgent` + `App` + one state-scoped tool (`check_order_status`).
- `test_agent.py`: offline unit tests + `InMemoryRunner` with a deterministic `_FakeLlm`.
- `eval_offline.py`: deterministic behavioral check exiting non-zero on failure.
- `verify.py`: single offline CI gate command.

See [docs/ADK_PLAYBOOK.md](../../docs/ADK_PLAYBOOK.md) and [docs/WORKSHOP_1H.md](../../docs/WORKSHOP_1H.md) for the full onboarding kit.
