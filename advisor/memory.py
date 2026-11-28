"""Cross-session customer preference memory with explicit retention TTL and GDPR erasure (W4 / SPEC-013).

- Local / Cloud Run SQLite-backed preference store (`CustomerMemoryStore`) with closed key allowlist,
  explicit `expires_at` TTL (`MEMORY_RETENTION_DAYS`, default 90), and hard-delete GDPR path.
- Identity (`user:id`) is read strictly from ADK `tool_context.state`, never from LLM arguments.
- Also provides `build_memory_service()` wiring ADK 2.13.0 `InMemoryMemoryService` (offline/tests)
  or `VertexAiMemoryBankService` (managed GCP Memory Bank).
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from google.adk.memory import BaseMemoryService, InMemoryMemoryService
from google.adk.tools import ToolContext

ALLOWED_PREF_KEYS = frozenset({"skin_type", "concerns", "allergies", "preferred_store", "budget_tier"})
DEFAULT_RETENTION_DAYS = int(os.getenv("MEMORY_RETENTION_DAYS", "90"))


def build_memory_service(backend: str | None = None) -> BaseMemoryService:
    """Instantiate the configured ADK 2.13.0 memory service (`in_memory` or `vertex_memory_bank`)."""
    mode = (backend or os.getenv("MEMORY_BACKEND", "in_memory")).strip().lower()
    if mode == "in_memory":
        return InMemoryMemoryService()
    if mode == "vertex_memory_bank":
        from google.adk.memory import VertexAiMemoryBankService

        return VertexAiMemoryBankService(
            project=os.getenv("GOOGLE_CLOUD_PROJECT"),
            location=os.getenv("GOOGLE_CLOUD_LOCATION", "europe-west1"),
            agent_engine_id=os.getenv("AGENT_ENGINE_ID"),
        )
    raise ValueError(f"Unsupported MEMORY_BACKEND: {mode!r}")


class CustomerMemoryStore:
    """Thread-safe SQLite preference store with per-user isolation, TTL, and hard deletion."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._explicit_path = db_path
        self._lock = threading.RLock()

    def _path(self) -> Path:
        if self._explicit_path is not None:
            self._explicit_path.parent.mkdir(parents=True, exist_ok=True)
            return self._explicit_path
        data_dir = Path(os.getenv("BACKEND_DATA_DIR", ".data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "customer_memory.db"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path()), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS customer_memory (
                    user_id TEXT NOT NULL,
                    pref_key TEXT NOT NULL,
                    pref_value TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    PRIMARY KEY (user_id, pref_key)
                )
                """
            )
        return conn

    def save(
        self,
        user_id: str,
        key: str,
        value: str,
        *,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = float(now if now is not None else time.time())
        expires_at = ts + max(1, int(retention_days)) * 86400
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO customer_memory (user_id, pref_key, pref_value, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, pref_key) DO UPDATE SET
                    pref_value = excluded.pref_value,
                    updated_at = excluded.updated_at,
                    expires_at = excluded.expires_at
                """,
                (user_id, key, value, ts, expires_at),
            )
        return {"key": key, "value": value, "expires_at": expires_at}

    def get_all(self, user_id: str, *, now: float | None = None) -> dict[str, str]:
        ts = float(now if now is not None else time.time())
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT pref_key, pref_value FROM customer_memory WHERE user_id = ? AND expires_at > ?",
                (user_id, ts),
            ).fetchall()
        return {r["pref_key"]: r["pref_value"] for r in rows}

    def forget_user(self, user_id: str) -> int:
        """GDPR hard delete: permanently remove all stored preferences for `user_id`."""
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM customer_memory WHERE user_id = ?", (user_id,))
            return int(cur.rowcount)


_default_store = CustomerMemoryStore()


def _require_user_id(tool_context: ToolContext | None) -> str | None:
    state = getattr(tool_context, "state", None) if tool_context is not None else None
    if state is None:
        return None
    uid = str(state.get("user:id") or "").strip()
    return uid or None


def save_customer_preference(
    key: str,
    value: str,
    tool_context: ToolContext | None = None,
    *,
    store: CustomerMemoryStore | None = None,
) -> dict[str, Any]:
    """Save a customer beauty preference across sessions with an explicit retention TTL.

    Customer identity is read strictly from `tool_context.state['user:id']`.
    Args:
        key: Allowed preference key ("skin_type", "concerns", "allergies", "preferred_store", "budget_tier").
        value: Preference value (non-empty, max 120 chars).
    Returns: {"status": "ok", "key", "value", "retention_days"} or {"status": "error", ...}.
    """
    uid = _require_user_id(tool_context)
    if not uid:
        return {"status": "error", "error_type": "missing_user_context", "message": "Missing user:id in session state."}
    clean_key = (key or "").strip().lower()
    if clean_key not in ALLOWED_PREF_KEYS:
        return {
            "status": "error",
            "error_type": "invalid_key",
            "message": f"Unsupported preference key. Allowed: {sorted(ALLOWED_PREF_KEYS)}.",
        }
    clean_val = (value or "").strip()[:120]
    if not clean_val:
        return {"status": "error", "error_type": "invalid_value", "message": "Preference value cannot be empty."}
    target = store or _default_store
    saved = target.save(uid, clean_key, clean_val)
    return {"status": "ok", "key": saved["key"], "value": saved["value"], "retention_days": DEFAULT_RETENTION_DAYS}


def get_customer_preferences(
    tool_context: ToolContext | None = None,
    *,
    store: CustomerMemoryStore | None = None,
) -> dict[str, Any]:
    """Retrieve all non-expired cross-session preferences for the authenticated customer."""
    uid = _require_user_id(tool_context)
    if not uid:
        return {"status": "error", "error_type": "missing_user_context", "message": "Missing user:id in session state."}
    target = store or _default_store
    prefs = target.get_all(uid)
    return {"status": "ok", "preferences": prefs, "count": len(prefs)}


def forget_customer_memory(
    tool_context: ToolContext | None = None,
    *,
    store: CustomerMemoryStore | None = None,
) -> dict[str, Any]:
    """GDPR right-to-erasure ('forget me'): permanently delete all stored preferences for this customer."""
    uid = _require_user_id(tool_context)
    if not uid:
        return {"status": "error", "error_type": "missing_user_context", "message": "Missing user:id in session state."}
    target = store or _default_store
    deleted = target.forget_user(uid)
    return {
        "status": "deleted",
        "deleted_count": deleted,
        "message": "Toutes vos préférences enregistrées ont été définitivement supprimées.",
    }
