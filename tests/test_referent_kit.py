"""Offline verification tests for W9 (SPEC-018): ADK Referent Kit, Starter Template, and 9 Skills."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_starter_agent_template_verify_passes_offline():
    script = ROOT / "templates" / "starter-agent" / "verify.py"
    assert script.exists()
    res = subprocess.run(
        [sys.executable, str(script)],
        cwd=script.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"starter-agent verify failed:\n{res.stdout}\n{res.stderr}"


def test_all_nine_agent_skills_exist_with_valid_frontmatter():
    expected_skills = (
        "implement-spec",
        "debug-failure",
        "verify-change",
        "review-adk-tool",
        "handover",
        "write-spec",
        "add-adk-tool",
        "add-eval-case",
        "explain-back",
    )
    agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for skill in expected_skills:
        skill_file = ROOT / ".agents" / "skills" / skill / "SKILL.md"
        assert skill_file.exists(), f"missing skill: {skill}"
        content = skill_file.read_text(encoding="utf-8")
        assert content.startswith("---\n") and f"name: {skill}" in content
        assert skill in agents_md


def test_playbook_and_workshop_docs_exist_and_cover_core_topics():
    playbook = (ROOT / "docs" / "ADK_PLAYBOOK.md").read_text(encoding="utf-8")
    for required in ("DatabaseSessionService", "require_confirmation=True", "Idempotency-Key", "OTEL_TRACES_SAMPLER=always_on"):
        assert required in playbook

    workshop = (ROOT / "docs" / "WORKSHOP_1H.md").read_text(encoding="utf-8")
    for required in ("Exercise 1", "Exercise 2", "Exercise 3", "templates/starter-agent/"):
        assert required in workshop
