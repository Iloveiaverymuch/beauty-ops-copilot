"""Signed-token authentication, real user registration/login (scrypt), RBAC, and session ownership.

Uses stdlib HMAC-SHA256 signed bearer tokens and stdlib `hashlib.scrypt` password hashing
with per-user random salts so offline verification stays zero-dependency and zero-network.
In production on GCP, this layer maps directly to OIDC / Identity-Aware Proxy (IAP) or API Gateway JWTs.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, Header, HTTPException

Role = Literal["customer", "reviewer"]

_DEFAULT_DEV_SECRET = "dev-local-auth-secret-do-not-use-in-prod"
ALLOWED_STORES = frozenset({"paris-rivoli", "lyon-part-dieu", "nanterre", "lille-centre", "marseille-prado"})
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: Role


@dataclass(frozen=True)
class UserProfile:
    user_id: str
    email: str
    display_name: str
    role: Role
    store: str

    def to_public_dict(self) -> dict[str, Any]:
        return asdict(self)


def _secret(override: str | None = None) -> bytes:
    val = override if override is not None else os.getenv("AUTH_SECRET", _DEFAULT_DEV_SECRET)
    return val.encode("utf-8")


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(encoded: str) -> bytes:
    pad = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + pad)


def hash_password(password: str) -> str:
    """Hash password with stdlib scrypt + per-user random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${_b64e(salt)}${_b64e(dk)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification of a scrypt password hash."""
    try:
        scheme, salt_b64, dk_b64 = stored.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = _b64d(salt_b64)
        expected = _b64d(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=len(expected))
        return hmac.compare_digest(expected, actual)
    except Exception:
        return False


def issue_token(
    user_id: str,
    role: Role = "customer",
    ttl_s: int = 3600,
    secret: str | None = None,
) -> str:
    """Mint a signed bearer token carrying subject, role, and expiry."""
    if not user_id or not user_id.strip():
        raise ValueError("user_id must be non-empty")
    if role not in ("customer", "reviewer"):
        raise ValueError(f"unsupported role: {role}")
    payload = {
        "sub": user_id.strip(),
        "role": role,
        "exp": int(time.time()) + int(ttl_s),
    }
    payload_b64 = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(_secret(secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64e(sig)}"


def verify_token(token: str, secret: str | None = None) -> Principal:
    """Validate token signature, structure, role, and expiry. Raises HTTP 401 on failure."""
    if not token or "." not in token:
        raise HTTPException(status_code=401, detail="invalid authentication token")
    parts = token.split(".")
    if len(parts) != 2:
        raise HTTPException(status_code=401, detail="invalid authentication token")
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(_secret(secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        actual_sig = _b64d(sig_b64)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="invalid token encoding") from exc
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise HTTPException(status_code=401, detail="invalid token signature")
    try:
        payload = json.loads(_b64d(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="invalid token payload") from exc
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp < time.time():
        raise HTTPException(status_code=401, detail="token expired")
    sub = payload.get("sub")
    role = payload.get("role")
    if not isinstance(sub, str) or not sub.strip() or role not in ("customer", "reviewer"):
        raise HTTPException(status_code=401, detail="invalid token claims")
    return Principal(user_id=sub.strip(), role=role)


def require_authenticated(authorization: str | None = Header(default=None)) -> Principal:
    """FastAPI dependency requiring a valid Bearer token."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    return verify_token(token)


def require_reviewer(principal: Principal = Depends(require_authenticated)) -> Principal:
    """FastAPI dependency requiring an authenticated reviewer role."""
    if principal.role != "reviewer":
        raise HTTPException(status_code=403, detail="reviewer role required")
    return principal


class UserStore:
    """Persistent user registry (SQLite locally, in-memory when SESSIONS=memory)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mem_by_email: dict[str, dict[str, Any]] = {}
        self._mem_by_id: dict[str, dict[str, Any]] = {}

    def _use_memory(self) -> bool:
        return os.getenv("SESSIONS", "sqlite") == "memory"

    def _db_path(self) -> Path:
        data_dir = Path(os.getenv("BACKEND_DATA_DIR", ".data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "users.db"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path()), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    store TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
        return conn

    def _to_profile(self, row: dict[str, Any] | sqlite3.Row) -> UserProfile:
        return UserProfile(
            user_id=row["user_id"],
            email=row["email"],
            display_name=row["display_name"],
            role=row["role"],
            store=row["store"],
        )

    def create_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        store: str = "lille-centre",
        role: Role = "customer",
    ) -> UserProfile:
        clean_email = (email or "").strip().lower()
        if not _EMAIL_RE.match(clean_email):
            raise HTTPException(status_code=422, detail="invalid email address")
        if not password or len(password) < 8:
            raise HTTPException(status_code=422, detail="password must be at least 8 characters")
        clean_store = (store or "lille-centre").strip().lower()
        if clean_store not in ALLOWED_STORES:
            raise HTTPException(status_code=422, detail=f"unsupported store: {clean_store}")
        clean_name = (display_name or clean_email.split("@", 1)[0]).strip()[:60]
        prefix = "rev-" if role == "reviewer" else "cust-"
        user_id = prefix + hashlib.sha256(clean_email.encode("utf-8")).hexdigest()[:10]
        pw_hash = hash_password(password)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")

        with self._lock:
            if self._use_memory():
                if clean_email in self._mem_by_email:
                    raise HTTPException(status_code=409, detail="email already registered")
                rec = {
                    "user_id": user_id,
                    "email": clean_email,
                    "password_hash": pw_hash,
                    "display_name": clean_name,
                    "role": role,
                    "store": clean_store,
                    "created_at": now,
                }
                self._mem_by_email[clean_email] = rec
                self._mem_by_id[user_id] = rec
                return self._to_profile(rec)

            conn = self._connect()
            try:
                with conn:
                    existing = conn.execute("SELECT 1 FROM users WHERE email = ?", (clean_email,)).fetchone()
                    if existing is not None:
                        raise HTTPException(status_code=409, detail="email already registered")
                    conn.execute(
                        "INSERT INTO users (user_id, email, password_hash, display_name, role, store, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (user_id, clean_email, pw_hash, clean_name, role, clean_store, now),
                    )
                return UserProfile(
                    user_id=user_id, email=clean_email, display_name=clean_name, role=role, store=clean_store
                )
            finally:
                conn.close()

    def authenticate(self, email: str, password: str) -> UserProfile:
        clean_email = (email or "").strip().lower()
        with self._lock:
            if self._use_memory():
                rec = self._mem_by_email.get(clean_email)
                if not rec or not verify_password(password or "", rec["password_hash"]):
                    raise HTTPException(status_code=401, detail="invalid email or password")
                return self._to_profile(rec)

            conn = self._connect()
            try:
                row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
                if row is None or not verify_password(password or "", row["password_hash"]):
                    raise HTTPException(status_code=401, detail="invalid email or password")
                return self._to_profile(row)
            finally:
                conn.close()

    def get_by_id(self, user_id: str) -> UserProfile | None:
        with self._lock:
            if self._use_memory():
                rec = self._mem_by_id.get(user_id)
                return self._to_profile(rec) if rec else None
            conn = self._connect()
            try:
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
                return self._to_profile(row) if row else None
            finally:
                conn.close()

    def seed_demo_reviewer_if_enabled(self) -> None:
        """Seed one local reviewer account when SEED_DEMO_REVIEWER=1 (e.g. run_demo.sh)."""
        if os.getenv("SEED_DEMO_REVIEWER", "0") != "1":
            return
        try:
            self.create_user(
                email=os.getenv("DEMO_REVIEWER_EMAIL", "ops@retail-group.com"),
                password=os.getenv("DEMO_REVIEWER_PASSWORD", "OpsReview2026!"),
                display_name="Marie (Ops Reviewer)",
                store="lille-centre",
                role="reviewer",
            )
        except HTTPException as exc:
            if exc.status_code != 409:
                raise

    def clear_memory(self) -> None:
        with self._lock:
            self._mem_by_email.clear()
            self._mem_by_id.clear()


class SessionOwnershipStore:
    """Tracks thread_id -> owner_id bindings to block cross-customer session takeover."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mem: dict[str, str] = {}

    def _use_memory(self) -> bool:
        return os.getenv("SESSIONS", "sqlite") == "memory"

    def _db_path(self) -> Path:
        data_dir = Path(os.getenv("BACKEND_DATA_DIR", ".data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "session_owners.db"

    def bind_or_verify(self, thread_id: str, user_id: str) -> None:
        """Bind an unbound thread_id to user_id, or raise HTTP 403 if owned by someone else."""
        with self._lock:
            if self._use_memory():
                existing = self._mem.get(thread_id)
                if existing is None:
                    self._mem[thread_id] = user_id
                    return
                if existing != user_id:
                    raise HTTPException(status_code=403, detail="session belongs to another user")
                return

            conn = sqlite3.connect(str(self._db_path()), check_same_thread=False)
            try:
                with conn:
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS session_owners ("
                        "thread_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL)"
                    )
                    row = conn.execute(
                        "SELECT owner_id FROM session_owners WHERE thread_id = ?",
                        (thread_id,),
                    ).fetchone()
                    if row is None:
                        conn.execute(
                            "INSERT INTO session_owners (thread_id, owner_id) VALUES (?, ?)",
                            (thread_id, user_id),
                        )
                    elif row[0] != user_id:
                        raise HTTPException(status_code=403, detail="session belongs to another user")
            finally:
                conn.close()

    def list_threads_for_user(self, user_id: str) -> list[str]:
        with self._lock:
            if self._use_memory():
                return [tid for tid, owner in self._mem.items() if owner == user_id]
            db = self._db_path()
            if not db.exists():
                return []
            conn = sqlite3.connect(str(db), check_same_thread=False)
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS session_owners ("
                    "thread_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL)"
                )
                rows = conn.execute(
                    "SELECT thread_id FROM session_owners WHERE owner_id = ?", (user_id,)
                ).fetchall()
                return [r[0] for r in rows]
            finally:
                conn.close()

    def clear_memory(self) -> None:
        with self._lock:
            self._mem.clear()


users_store = UserStore()
session_owners = SessionOwnershipStore()
