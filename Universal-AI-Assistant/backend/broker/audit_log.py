"""Append-only, hash-chained audit event store for trusted backend services."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # PostgreSQL is optional for local SQLite development.
    psycopg = None
    dict_row = None


class _PostgresConnection:
    """Small DB-API adapter so existing trusted broker SQL can use psycopg."""
    is_postgres = True

    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, params=()):
        return self.connection.execute(sql.replace("?", "%s"), params)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


def _postgres_url():
    return os.environ.get("UAA_DATABASE_URL", "").strip()

GENESIS = "0" * 64
_ALLOWED_EVENTS = {
    "artifact.ingested", "artifact.scan_started", "artifact.scan_failed", "artifact.approved",
    "artifact.rejected", "artifact.deleted", "artifact.expired", "artifact.purged",
    "job.created", "job.leased", "job.started", "job.succeeded", "job.failed",
    "job.cancelled", "job.lease_expired", "job.heartbeat",
    "owner.approval.granted", "owner.approval.denied",
}


class AuditIntegrityError(RuntimeError):
    pass


class AuditLog:
    """Append-only SQLite log; triggers prevent ordinary UPDATE/DELETE mutation."""

    @staticmethod
    def ensure_schema(db) -> None:
        if getattr(db, "is_postgres", False):
            db.execute("""
                CREATE TABLE IF NOT EXISTS audit_events (
                    sequence BIGSERIAL PRIMARY KEY,
                    event_id TEXT NOT NULL UNIQUE,
                    occurred_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    resource_id TEXT,
                    details_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL UNIQUE
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS audit_events_scope_idx ON audit_events(actor_id, workspace_id, sequence)")
            return
        db.execute("""
            CREATE TABLE IF NOT EXISTS audit_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                occurred_at TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                resource_id TEXT,
                details_json TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL UNIQUE
            )
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS audit_events_no_update
            BEFORE UPDATE ON audit_events BEGIN
                SELECT RAISE(ABORT, 'audit events are append-only');
            END
        """)
        db.execute("""
            CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
            BEFORE DELETE ON audit_events BEGIN
                SELECT RAISE(ABORT, 'audit events are append-only');
            END
        """)

    def __init__(self, database: str | Path):
        self.database = str(database)
        if not _postgres_url() and self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            self.ensure_schema(db)
        if not _postgres_url() and self.database != ":memory:":
            Path(self.database).chmod(0o600)

    @contextmanager
    def _connect(self):
        url = _postgres_url()
        if url:
            if psycopg is None:
                raise RuntimeError("psycopg is required when UAA_DATABASE_URL is configured")
            raw = psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
            db = _PostgresConnection(raw)
        else:
            raw = sqlite3.connect(self.database, timeout=10, isolation_level="IMMEDIATE")
            raw.row_factory = sqlite3.Row
            db = raw
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _canonical(value: dict[str, Any]) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)

    @classmethod
    def append_in_transaction(cls, db: sqlite3.Connection, *, event_type: str,
                              actor_id: str, workspace_id: str,
                              resource_id: str | None = None,
                              details: dict[str, Any] | None = None) -> dict[str, Any]:
        if event_type not in _ALLOWED_EVENTS:
            raise ValueError("event type is not allowlisted")
        if not all(isinstance(v, str) and v.strip() and len(v) <= 256
                   for v in (actor_id, workspace_id)):
            raise ValueError("trusted actor and workspace IDs are required")
        if resource_id is not None and (not isinstance(resource_id, str) or len(resource_id) > 256):
            raise ValueError("invalid resource ID")
        if details is None:
            details = {}
        if not isinstance(details, dict):
            raise ValueError("event details must be an object")
        details_json = cls._canonical(details)
        if len(details_json.encode("utf-8")) > 16 * 1024:
            raise ValueError("audit details exceed 16 KiB")
        occurred = datetime.now(timezone.utc).isoformat()
        event_id = str(uuid.uuid4())
        if getattr(db, "is_postgres", False):
            # Serialize hash-chain appends across all gateway/worker processes.
            db.execute("SELECT pg_advisory_xact_lock(hashtext('uaa-audit-chain'))")
        previous = db.execute(
            "SELECT event_hash FROM audit_events ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        previous_hash = previous["event_hash"] if previous else GENESIS
        payload = {
            "event_id": event_id, "occurred_at": occurred,
            "event_type": event_type, "actor_id": actor_id,
            "workspace_id": workspace_id, "resource_id": resource_id,
            "details_json": details_json, "previous_hash": previous_hash,
        }
        event_hash = hashlib.sha256(cls._canonical(payload).encode("utf-8")).hexdigest()
        db.execute("""
            INSERT INTO audit_events(event_id, occurred_at, event_type, actor_id,
                workspace_id, resource_id, details_json, previous_hash, event_hash)
            VALUES(?,?,?,?,?,?,?,?,?)
        """, (event_id, occurred, event_type, actor_id, workspace_id,
              resource_id, details_json, previous_hash, event_hash))
        return {**payload, "event_hash": event_hash}

    def append(self, *, event_type: str, actor_id: str, workspace_id: str,
               resource_id: str | None = None,
               details: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._connect() as db:
            return self.append_in_transaction(
                db, event_type=event_type, actor_id=actor_id,
                workspace_id=workspace_id, resource_id=resource_id, details=details)

    def list_events(self, *, actor_id: str, workspace_id: str,
                    after_sequence: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        if not all(isinstance(v, str) and v.strip() for v in (actor_id, workspace_id)):
            raise ValueError("actor and workspace scope are required")
        if after_sequence < 0 or not 1 <= limit <= 500:
            raise ValueError("invalid audit pagination")
        with self._connect() as db:
            rows = db.execute("""
                SELECT * FROM audit_events
                WHERE actor_id=? AND workspace_id=? AND sequence>?
                ORDER BY sequence LIMIT ?
            """, (actor_id, workspace_id, after_sequence, limit)).fetchall()
        return [{
            "sequence": row["sequence"], "event_id": row["event_id"],
            "occurred_at": row["occurred_at"], "event_type": row["event_type"],
            "actor_id": row["actor_id"], "workspace_id": row["workspace_id"],
            "resource_id": row["resource_id"], "details": json.loads(row["details_json"]),
            "previous_hash": row["previous_hash"], "event_hash": row["event_hash"],
        } for row in rows]

    def verify_chain(self) -> bool:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM audit_events ORDER BY sequence").fetchall()
        previous_hash = GENESIS
        for row in rows:
            payload = {
                "event_id": row["event_id"], "occurred_at": row["occurred_at"],
                "event_type": row["event_type"], "actor_id": row["actor_id"],
                "workspace_id": row["workspace_id"], "resource_id": row["resource_id"],
                "details_json": row["details_json"], "previous_hash": row["previous_hash"],
            }
            expected = hashlib.sha256(self._canonical(payload).encode("utf-8")).hexdigest()
            if row["previous_hash"] != previous_hash or row["event_hash"] != expected:
                raise AuditIntegrityError(f"audit chain integrity failure at sequence {row['sequence']}")
            previous_hash = row["event_hash"]
        return True
