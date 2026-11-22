from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")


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
