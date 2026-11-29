# W9 — ADK Referent Onboarding Kit & Reusable Skills

## Problem
Scaling agentic AI across a multi-year retail engineering organization fails if best practices live only in one engineer's head. New squads repeat the same mistakes (in-memory sessions, LLM-supplied user IDs, unguarded writes, missing offline eval gates).

## Mental Model (One Line)
Codify every proven pattern into three reusable assets: a grounded **Playbook**, a copy-ready **Starter Template** with its own offline `verify.py`, and a **1-Hour Hands-On Workshop** backed by automated agent skills.

## Where It Lives in the Code
- Engineering Playbook: `docs/ADK_PLAYBOOK.md`
- Copy-ready Starter Template: `templates/starter-agent/` (`agent.py`, `test_agent.py`, `eval_offline.py`, `verify.py`, `README.md`)
- 60-minute Workshop: `docs/WORKSHOP_1H.md`
- Agent Skills: `.agents/skills/` (`write-spec`, `add-adk-tool`, `add-eval-case`, `explain-back`, plus existing 5)
- Verification tests: `tests/test_referent_kit.py`
