#!/usr/bin/env python3
"""One-command zero-cost offline verification for templates/starter-agent/."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    steps = [
        ("Starter Agent Unit & Runner Tests", [sys.executable, "-m", "pytest", "-q", str(HERE / "test_agent.py")]),
        ("Starter Agent Offline Eval", [sys.executable, str(HERE / "eval_offline.py")]),
    ]
    for label, cmd in steps:
        print(f"▶ {label}")
        res = subprocess.run(cmd, cwd=HERE)
        if res.returncode != 0:
            print(f"✖ {label} FAILED")
            return 1
    print("✅ Starter agent verification PASSED (0 network, 0 cloud cost).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
