---
name: write-spec
description: Turns a feature or hardening request into a self-contained SPEC-NNN document from docs/specs/TEMPLATE.md with acceptance criteria mapped directly to tests.
---

# Write Spec Skill

Use this skill before implementing any new capability, refactor, or reliability fix.

## Workflow
1. **Check Existing Specs & Code**:
   - Inspect `docs/specs/` to pick the next sequential number (`SPEC-NNN`).
   - Verify real installed ADK APIs in `.venv` (`uv pip show google-adk`) before naming classes or parameters.
2. **Author `docs/specs/SPEC-NNN-<slug>.md` using `docs/specs/TEMPLATE.md`**:
   - **Self-contained**: must be readable without opening the rest of the repo.
   - **Confidentiality**: use neutral retail wording; never include client names or internal product names.
   - **Explicit contracts**: input/output schemas, state reads/writes (`user:`, `temp:`), HTTP/error codes, and failure modes.
   - **Testable acceptance criteria**: map every requirement to a concrete offline test in `tests/`.
3. **Register & Request Approval**:
   - Present the spec to the user and **wait for explicit approval** before modifying implementation code.
