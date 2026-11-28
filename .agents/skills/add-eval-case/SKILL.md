---
name: add-eval-case
description: Adds a golden evaluation case (offline + live) with expected tool trajectory, deterministic assertions, and LLM-as-a-judge rubric criteria.
---

# Add Eval Case Skill

Use this skill when turning a bug fix, thumbs-down feedback (`backend/llmops.py`), or new capability into a permanent regression case.

## Workflow
1. **Sanitize & Anonymize**:
   - Strip all PII (emails, phone numbers, real order/claim/customer IDs) before adding to `evals/`.
2. **Define Expected Trajectory & Deterministic Checks**:
   - Add the case to `evals/adk/beauty_advisor.evalset.json` with expected tool calls (`tool_uses`) and reference answer.
   - Wire deterministic checks in `evals/adk/custom_evaluators.py` (citations, filter compliance, canary leak scan, forbidden off-topic answer, no false refund promise).
   - Ensure the offline fixture in `evals/adk/run_adk_eval.py` mirrors the real tool's Pydantic/dict schema.
3. **Verify Non-Zero Gate**:
   - Run `uv run python -m evals.adk.run_adk_eval --offline` and confirm exit code `0`.
   - Add a unit test in `tests/test_adk_eval.py` proving a violated assertion fails the evaluator.
4. **Document**:
   - Record any new live Vertex AI `EvalTask` run in `evals/FINDINGS.md` with exact sample size `n`.
