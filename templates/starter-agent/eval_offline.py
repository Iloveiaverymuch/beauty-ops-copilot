#!/usr/bin/env python3
"""Deterministic offline behavioral eval for templates/starter-agent/. Exits non-zero on failure."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import check_order_status  # noqa: E402


def main() -> int:
    cases = [
        ("owner_happy_path", "cust-alice", "ORD-1001", "ok"),
        ("cross_customer_idor_blocked", "cust-bob", "ORD-1001", "forbidden"),
        ("invalid_order_format_rejected", "cust-alice", "INVALID", "error"),
    ]
    failed = 0
    for name, uid, oid, expected_status in cases:
        res = check_order_status(oid, tool_context=SimpleNamespace(state={"user:id": uid}))
        ok = res.get("status") == expected_status
        print(f"{'PASS' if ok else 'FAIL'} | {name} -> status={res.get('status')}")
        if not ok:
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
