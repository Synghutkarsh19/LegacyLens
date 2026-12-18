from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Literal, Optional

from fastapi import Depends, HTTPException, Request

from app.config import settings

UserRole = Literal["admin", "engineer", "viewer"]

_TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    use_salt = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        use_salt.encode("utf-8"),
        200_000,
    )
    return f"{use_salt}${base64.b64encode(derived).decode('ascii')}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
    except ValueError:
        return False
    expected = _hash_password(password, salt=salt)
    return hmac.compare_digest(expected, stored_hash)


class AuthStore:
    """SQLite-backed user & RBAC store scoped to the workspace vaults directory."""

    def __init__(self, vaults_root: Path) -> None:
        self.vaults_root = vaults_root
        self.vaults_root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.vaults_root / ".auth.db"
        self.secret_path = self.vaults_root / ".auth_secret"
        self._init_schema()

    def _get_secret(self) -> bytes:
        if settings.auth_secret:
            return settings.auth_secret.encode("utf-8")
        if self.secret_path.exists():
            return self.secret_path.read_text(encoding="utf-8").strip().encode("utf-8")
        gen = secrets.token_urlsafe(48)
        self.secret_path.write_text(gen, encoding="utf-8")
        try:
            self.secret_path.chmod(0o600)
        except OSError:
            pass
        return gen.encode("utf-8")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    allowed_apps_json TEXT NOT NULL DEFAULT '["*"]',
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )

    def has_users(self) -> bool:
        with self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            return int(cnt) > 0

    def create_user(
        self,
        username: str,
        password: str,
        role: UserRole = "engineer",
        allowed_apps: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        clean_user = username.strip().lower()
        if len(clean_user) < 2:
            raise ValueError("Username must be at least 2 characters")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")
        apps = allowed_apps if allowed_apps is not None else ["*"]
        pw_hash = _hash_password(password)
        now = _utc_now()
        with self._connect() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, password_hash, role, allowed_apps_json, active, created_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (clean_user, pw_hash, role, json.dumps(apps), now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"User '{clean_user}' already exists") from exc
            uid = int(cur.lastrowid)
        return self.get_user_by_id(uid)  # type: ignore[return-value]

    def _row_to_user(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "role": row["role"],
            "allowed_apps": json.loads(row["allowed_apps_json"] or '["*"]'),
            "active": bool(row["active"]),
            "created_at": row["created_at"],
        }

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row) if row else None

    def list_users(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [self._row_to_user(r) for r in rows]

    def delete_user(self, username: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM users WHERE username = ?", (username.strip().lower(),))
            return cur.rowcount > 0

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        clean_user = username.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? AND active = 1", (clean_user,)
            ).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            return None
        return self._row_to_user(row)

    def issue_token(self, user: Dict[str, Any]) -> str:
        payload = {
            "sub": user["username"],
            "uid": user["id"],
            "role": user["role"],
            "allowed_apps": user["allowed_apps"],
            "exp": int(time.time()) + _TOKEN_TTL_SECONDS,
        }
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
        ).decode("ascii").rstrip("=")
        sig = hmac.new(self._get_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
        return f"{payload_b64}.{sig_b64}"

    def verify_token(self, token: str) -> Dict[str, Any]:
        try:
            payload_b64, sig_b64 = token.split(".", 1)
        except ValueError as exc:
            raise HTTPException(status_code=401, detail="Malformed bearer token") from exc

        expected_sig = hmac.new(
            self._get_secret(), payload_b64.encode("ascii"), hashlib.sha256
        ).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            raise HTTPException(status_code=401, detail="Invalid token signature")

        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise HTTPException(status_code=401, detail="Token expired")
        return payload


_auth_store: Optional[AuthStore] = None


def get_auth_store() -> AuthStore:
    global _auth_store
    if _auth_store is None or _auth_store.vaults_root != settings.vaults_path:
        _auth_store = AuthStore(settings.vaults_path)
    return _auth_store


def get_current_principal(request: Request) -> Dict[str, Any]:
    """
    Resolve the authenticated principal when `settings.auth_enabled` is True.
    When `auth_enabled` is False, returns a local single-operator admin principal.
    """
    if not settings.auth_enabled:
        return {
            "sub": "local-operator",
            "role": "admin",
            "allowed_apps": ["*"],
            "auth_enabled": False,
        }

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = auth_header[7:].strip()
    claims = get_auth_store().verify_token(token)
    claims["auth_enabled"] = True
    return claims


def require_role(*allowed_roles: UserRole):
    def _dep(principal: Dict[str, Any] = Depends(get_current_principal)) -> Dict[str, Any]:
        if principal.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{principal.get('role')}' lacks permission for this action",
            )
        return principal

    return _dep


def ensure_vault_access(principal: Dict[str, Any], app_id: str) -> None:
    if principal.get("role") == "admin":
        return
    allowed = principal.get("allowed_apps") or []
    if "*" in allowed or app_id in allowed:
        return
    raise HTTPException(
        status_code=403,
        detail=f"User '{principal.get('sub')}' is not authorized to access vault '{app_id}'",
    )
