# SPEC-018: ADK Referent Onboarding Kit & Agent Skills (W9)

## 1. Problem Statement & Motivation
- **Context**: Enabling internal engineering squads to become autonomous **ADK referents** across a multi-year enterprise retail program.
- **Root Cause / Limitation**: Production patterns are implemented across `advisor/`, `backend/`, `copilot/`, `evals/`, and `infra/`, but there is no single practitioner playbook, no copy-ready starter template, no 60-minute hands-on workshop, and 4 key workflow skills (`write-spec`, `add-adk-tool`, `add-eval-case`, `explain-back`) are missing from `.agents/skills/`.

## 2. Proposed Deliverables
1. **`docs/ADK_PLAYBOOK.md`**: practitioner playbook covering agent anatomy, tool contract checklist, state scopes vs access control, callbacks vs plugins, two-tier evals, observability, honest cost, security, and real failure modes observed in `evals/FINDINGS.md`.
2. **`templates/starter-agent/`**: minimal, copy-ready ADK 2.13.0 starter kit (`agent.py`, `test_agent.py`, `eval_offline.py`, `verify.py`, `README.md`) with one safe typed tool (state-injected `user:id`, `temp:` turn counter) and zero-cost offline verification.
3. **`docs/WORKSHOP_1H.md`**: 60-minute hands-on ADK referent workshop (goal, minute-by-minute schedule, 3 progressive exercises, and complete solutions).
4. **4 New Skills in `.agents/skills/`** (and indexed in `AGENTS.md`):
   - `write-spec/SKILL.md`
   - `add-adk-tool/SKILL.md`
   - `add-eval-case/SKILL.md`
   - `explain-back/SKILL.md`
5. **`tests/test_referent_kit.py`**: runs `templates/starter-agent/verify.py` offline and validates all 9 skills, `docs/ADK_PLAYBOOK.md`, and `docs/WORKSHOP_1H.md`.

## 3. Verification & Acceptance Criteria
- [ ] `templates/starter-agent/verify.py` passes offline with exit code `0`.
- [ ] All 9 skills exist under `.agents/skills/*/SKILL.md` with valid YAML frontmatter and are listed in `AGENTS.md`.
- [ ] `uv run scripts/verify.py` passes (all pytest + 7/7 offline ADK evals + `scripts/check_docs.py`).
- [ ] `docs/PROJECT_HANDOVER.md` and `docs/learning/W09-adk-referent-kit.md` updated.
