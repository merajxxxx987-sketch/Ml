from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path

_ID = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def _connect() -> sqlite3.Connection:
    path = Path(os.getenv("UAA_SESSION_DB_PATH", "/data/uaa-sessions.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=5000")
    db.execute(
        """CREATE TABLE IF NOT EXISTS owner_sessions (
            token_id TEXT PRIMARY KEY,
            issued_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            revoked_at INTEGER
        )"""
    )
    db.execute("CREATE INDEX IF NOT EXISTS owner_sessions_expiry ON owner_sessions(expires_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS unlock_attempts (
        client_key TEXT NOT NULL,
        attempted_at INTEGER NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS unlock_attempts_client_time ON unlock_attempts(client_key,attempted_at)")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return db


def register_session(token_id: str, issued_at: int, expires_at: int) -> None:
    if not isinstance(token_id, str) or not _ID.fullmatch(token_id):
        raise ValueError("Invalid owner session identifier.")
    if type(issued_at) is not int or type(expires_at) is not int or not issued_at < expires_at or expires_at - issued_at > 3600:
        raise ValueError("Invalid owner session lifetime.")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM owner_sessions WHERE expires_at < ?", (int(time.time()) - 86400,))
        db.execute(
            "INSERT INTO owner_sessions(token_id,issued_at,expires_at,revoked_at) VALUES(?,?,?,NULL)",
            (token_id, issued_at, expires_at),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def record_unlock_attempt(client_key: str, *, max_attempts: int = 5, window_seconds: int = 900, now: int | None = None) -> bool:
    """Atomically record an unlock attempt in the shared session database."""
    if not isinstance(client_key, str) or not client_key or len(client_key) > 128:
        raise ValueError("Invalid unlock client key.")
    if type(max_attempts) is not int or not 1 <= max_attempts <= 20:
        raise ValueError("Invalid unlock attempt limit.")
    if type(window_seconds) is not int or not 1 <= window_seconds <= 86400:
        raise ValueError("Invalid unlock window.")
    current = int(time.time()) if now is None else now
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM unlock_attempts WHERE attempted_at <= ?", (current - window_seconds,))
        count = db.execute(
            "SELECT COUNT(*) FROM unlock_attempts WHERE client_key=? AND attempted_at > ?",
            (client_key, current - window_seconds),
        ).fetchone()[0]
        if count >= max_attempts:
            db.commit()
            return False
        db.execute("INSERT INTO unlock_attempts(client_key,attempted_at) VALUES(?,?)", (client_key, current))
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def clear_unlock_attempts(client_key: str) -> None:
    if not isinstance(client_key, str) or not client_key or len(client_key) > 128:
        raise ValueError("Invalid unlock client key.")
    db = _connect()
    try:
        db.execute("DELETE FROM unlock_attempts WHERE client_key=?", (client_key,))
    finally:
        db.close()


def is_session_active(token_id: str, issued_at: int, expires_at: int, *, now: int | None = None) -> bool:
    current = int(time.time()) if now is None else now
    db = _connect()
    try:
        row = db.execute(
            """SELECT issued_at,expires_at,revoked_at FROM owner_sessions WHERE token_id=?""",
            (token_id,),
        ).fetchone()
        return bool(
            row
            and row["revoked_at"] is None
            and int(row["issued_at"]) == issued_at
            and int(row["expires_at"]) == expires_at
            and int(row["expires_at"]) > current
        )
    finally:
        db.close()


def revoke_session(token_id: str, *, now: int | None = None) -> bool:
    current = int(time.time()) if now is None else now
    db = _connect()
    try:
        result = db.execute(
            """UPDATE owner_sessions SET revoked_at=?
               WHERE token_id=? AND revoked_at IS NULL AND expires_at>?""",
            (current, token_id, current),
        )
        return result.rowcount == 1
    finally:
        db.close()
