from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path

_EVENT_TYPES = {"task.started", "tool.requested", "tool.completed", "tool.failed", "tool.cancel_requested", "tool.cancel_failed", "tool.cancelled", "task.completed", "task.failed"}
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_AGENT = re.compile(r"^[a-z0-9_-]{1,32}$")
_OPERATION = re.compile(r"^[a-z][a-z0-9_.-]{1,39}$")


def _validate(task_id: str, agent_id: str, event_type: str, operation: str | None, job_id: str | None) -> None:
    if not isinstance(task_id, str) or not _ID.fullmatch(task_id):
        raise ValueError("Invalid task identifier.")
    if not isinstance(agent_id, str) or not _AGENT.fullmatch(agent_id):
        raise ValueError("Invalid agent identifier.")
    if event_type not in _EVENT_TYPES:
        raise ValueError("Invalid audit event type.")
    if operation is not None and (not isinstance(operation, str) or not _OPERATION.fullmatch(operation)):
        raise ValueError("Invalid audit operation.")
    if job_id is not None:
        uuid.UUID(job_id)


def _sqlite_connect():
    path = Path(os.getenv("UAA_TOOL_AUDIT_DB_PATH", "/data/uaa-tool-audit.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=5000")
    db.execute("""CREATE TABLE IF NOT EXISTS uaa_tool_audit (
        event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
        event_type TEXT NOT NULL, operation TEXT, job_id TEXT, status TEXT NOT NULL,
        created_at INTEGER NOT NULL, metadata_json TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_task_time ON uaa_tool_audit(task_id,created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_time ON uaa_tool_audit(created_at)")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return db


def record_event(task_id: str, agent_id: str, event_type: str, *, operation: str | None = None,
                 job_id: str | None = None, status: str = "unknown", metadata: dict | None = None,
                 now: int | None = None) -> str:
    _validate(task_id, agent_id, event_type, operation, job_id)
    if not isinstance(status, str) or not status or len(status) > 32:
        raise ValueError("Invalid audit status.")
    safe_metadata = {}
    if metadata:
        for key in ("provider", "model", "finishReason", "errorCode"):
            value = metadata.get(key)
            if isinstance(value, str):
                safe_metadata[key] = value[:120]
    event_id = str(uuid.uuid4())
    created_at = int(time.time()) if now is None else int(now)
    normalized_job = str(uuid.UUID(job_id)) if job_id is not None else None
    metadata_json = json.dumps(safe_metadata, separators=(",", ":"), sort_keys=True)
    if os.getenv("UAA_DATABASE_URL", "").strip():
        import psycopg
        dsn = os.getenv("UAA_DATABASE_URL", "").strip()
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise RuntimeError("UAA_DATABASE_URL must be a PostgreSQL connection URL.")
        with psycopg.connect(dsn, connect_timeout=5) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS uaa_tool_audit (
                event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                event_type TEXT NOT NULL, operation TEXT, job_id TEXT, status TEXT NOT NULL,
                created_at BIGINT NOT NULL, metadata_json JSONB NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_task_time ON uaa_tool_audit(task_id,created_at)")
            if normalized_job is not None:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("uaa-tool-cancel:" + normalized_job,))
                latest = db.execute("SELECT MAX(created_at) FROM uaa_tool_audit WHERE job_id=%s",
                                    (normalized_job,)).fetchone()[0]
                if latest is not None:
                    created_at = max(created_at, int(latest) + 1)
            db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_time ON uaa_tool_audit(created_at)")
            db.execute("""INSERT INTO uaa_tool_audit
                (event_id,task_id,agent_id,event_type,operation,job_id,status,created_at,metadata_json)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                (event_id, task_id, agent_id, event_type, operation, job_id, status, created_at, metadata_json))
            db.execute("DELETE FROM uaa_tool_audit WHERE created_at < %s", (created_at - 30 * 86400,))
    else:
        db = _sqlite_connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            if normalized_job is not None:
                latest = db.execute("SELECT MAX(created_at) FROM uaa_tool_audit WHERE job_id=?",
                                    (normalized_job,)).fetchone()[0]
                if latest is not None:
                    created_at = max(created_at, int(latest) + 1)
            db.execute("""INSERT INTO uaa_tool_audit
                (event_id,task_id,agent_id,event_type,operation,job_id,status,created_at,metadata_json)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (event_id, task_id, agent_id, event_type, operation, job_id, status, created_at, metadata_json))
            db.execute("DELETE FROM uaa_tool_audit WHERE created_at < ?", (created_at - 30 * 86400,))
            db.commit()
        finally:
            db.close()
    return event_id


def begin_cancellation(job_id: str) -> dict | None:
    """Atomically claim one cancellation attempt and append its audit event."""
    try:
        normalized = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid job identifier.")
    if os.getenv("UAA_DATABASE_URL", "").strip():
        import psycopg
        from psycopg.rows import dict_row
        dsn = os.getenv("UAA_DATABASE_URL", "").strip()
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS uaa_tool_audit (
                event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                event_type TEXT NOT NULL, operation TEXT, job_id TEXT, status TEXT NOT NULL,
                created_at BIGINT NOT NULL, metadata_json JSONB NOT NULL
            )""")
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("uaa-tool-cancel:" + normalized,))
            requested = db.execute("""SELECT task_id,agent_id,operation FROM uaa_tool_audit
                WHERE job_id=%s AND event_type='tool.requested' LIMIT 1""", (normalized,)).fetchone()
            if not requested:
                return None
            terminal = db.execute("""SELECT 1 FROM uaa_tool_audit WHERE job_id=%s
                AND event_type IN ('tool.completed','tool.failed','tool.cancelled') LIMIT 1""",
                (normalized,)).fetchone()
            if terminal:
                return None
            latest = db.execute("""SELECT event_type FROM uaa_tool_audit
                WHERE job_id=%s AND event_type IN ('tool.cancel_requested','tool.cancel_failed')
                ORDER BY created_at DESC LIMIT 1""", (normalized,)).fetchone()
            if latest and latest["event_type"] == "tool.cancel_requested":
                return None
            created_at = int(time.time())
            prior = db.execute("SELECT MAX(created_at) AS latest FROM uaa_tool_audit WHERE job_id=%s",
                               (normalized,)).fetchone()["latest"]
            if prior is not None:
                created_at = max(created_at, int(prior) + 1)
            db.execute("""INSERT INTO uaa_tool_audit
                (event_id,task_id,agent_id,event_type,operation,job_id,status,created_at,metadata_json)
                VALUES(%s,%s,%s,'tool.cancel_requested',%s,%s,'cancel_requested',%s,'{}'::jsonb)""",
                (str(uuid.uuid4()), requested["task_id"], requested["agent_id"],
                 requested["operation"], normalized, created_at))
            return dict(requested)
    db = _sqlite_connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        requested = db.execute("""SELECT task_id,agent_id,operation FROM uaa_tool_audit
            WHERE job_id=? AND event_type='tool.requested' LIMIT 1""", (normalized,)).fetchone()
        if not requested:
            return None
        terminal = db.execute("""SELECT 1 FROM uaa_tool_audit WHERE job_id=?
            AND event_type IN ('tool.completed','tool.failed','tool.cancelled') LIMIT 1""",
            (normalized,)).fetchone()
        if terminal:
            return None
        latest = db.execute("""SELECT event_type FROM uaa_tool_audit
            WHERE job_id=? AND event_type IN ('tool.cancel_requested','tool.cancel_failed')
            ORDER BY created_at DESC LIMIT 1""", (normalized,)).fetchone()
        if latest and latest["event_type"] == "tool.cancel_requested":
            return None
        created_at = int(time.time())
        prior = db.execute("SELECT MAX(created_at) FROM uaa_tool_audit WHERE job_id=?",
                           (normalized,)).fetchone()[0]
        if prior is not None:
            created_at = max(created_at, int(prior) + 1)
        db.execute("""INSERT INTO uaa_tool_audit
            (event_id,task_id,agent_id,event_type,operation,job_id,status,created_at,metadata_json)
            VALUES(?,?,?,'tool.cancel_requested',?,?,'cancel_requested',?,'{}')""",
            (str(uuid.uuid4()), requested["task_id"], requested["agent_id"],
             requested["operation"], normalized, created_at))
        db.commit()
        return dict(requested)
    finally:
        db.close()


def get_cancellable_job(job_id: str) -> dict | None:
    """Return pending work; failed cancellation may retry, terminal work cannot."""
    try:
        normalized = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid job identifier.")
    if os.getenv("UAA_DATABASE_URL", "").strip():
        import psycopg
        from psycopg.rows import dict_row
        dsn = os.getenv("UAA_DATABASE_URL", "").strip()
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS uaa_tool_audit (
                event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                event_type TEXT NOT NULL, operation TEXT, job_id TEXT, status TEXT NOT NULL,
                created_at BIGINT NOT NULL, metadata_json JSONB NOT NULL
            )""")
            requested = db.execute("""SELECT task_id,agent_id,operation FROM uaa_tool_audit
                WHERE job_id=%s AND event_type='tool.requested' LIMIT 1""", (normalized,)).fetchone()
            if not requested:
                return None
            terminal = db.execute("""SELECT 1 FROM uaa_tool_audit WHERE job_id=%s
                AND event_type IN ('tool.completed','tool.failed','tool.cancelled') LIMIT 1""",
                (normalized,)).fetchone()
            if terminal:
                return None
            latest = db.execute("""SELECT event_type FROM uaa_tool_audit
                WHERE job_id=%s AND event_type IN ('tool.cancel_requested','tool.cancel_failed')
                ORDER BY created_at DESC LIMIT 1""", (normalized,)).fetchone()
            return None if latest and latest["event_type"] == "tool.cancel_requested" else dict(requested)
    db = _sqlite_connect()
    try:
        requested = db.execute("""SELECT task_id,agent_id,operation FROM uaa_tool_audit
            WHERE job_id=? AND event_type='tool.requested' LIMIT 1""", (normalized,)).fetchone()
        if not requested:
            return None
        terminal = db.execute("""SELECT 1 FROM uaa_tool_audit WHERE job_id=?
            AND event_type IN ('tool.completed','tool.failed','tool.cancelled') LIMIT 1""",
            (normalized,)).fetchone()
        if terminal:
            return None
        latest = db.execute("""SELECT event_type FROM uaa_tool_audit
            WHERE job_id=? AND event_type IN ('tool.cancel_requested','tool.cancel_failed')
            ORDER BY created_at DESC LIMIT 1""", (normalized,)).fetchone()
        return None if latest and latest["event_type"] == "tool.cancel_requested" else dict(requested)
    finally:
        db.close()


def list_events(*, limit: int = 50, task_id: str | None = None) -> list[dict]:
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Audit limit must be between 1 and 200.")
    if task_id is not None and (not isinstance(task_id, str) or not _ID.fullmatch(task_id)):
        raise ValueError("Invalid task identifier.")
    if os.getenv("UAA_DATABASE_URL", "").strip():
        import psycopg
        from psycopg.rows import dict_row
        dsn = os.getenv("UAA_DATABASE_URL", "").strip()
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS uaa_tool_audit (
                event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                event_type TEXT NOT NULL, operation TEXT, job_id TEXT, status TEXT NOT NULL,
                created_at BIGINT NOT NULL, metadata_json JSONB NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_task_time ON uaa_tool_audit(task_id,created_at)")
            db.execute("CREATE INDEX IF NOT EXISTS uaa_tool_audit_time ON uaa_tool_audit(created_at)")
            where = " WHERE task_id=%s" if task_id else ""
            rows = db.execute("SELECT * FROM uaa_tool_audit" + where + " ORDER BY created_at DESC LIMIT %s",
                              (task_id, limit) if task_id else (limit,)).fetchall()
            return [{
                "eventId": row["event_id"], "taskId": row["task_id"], "agentId": row["agent_id"],
                "eventType": row["event_type"], "operation": row["operation"], "jobId": row["job_id"],
                "status": row["status"], "createdAt": row["created_at"],
                "metadata": row["metadata_json"] if isinstance(row["metadata_json"], dict) else json.loads(row["metadata_json"]),
            } for row in rows]
    db = _sqlite_connect()
    try:
        if task_id:
            rows = db.execute("SELECT * FROM uaa_tool_audit WHERE task_id=? ORDER BY created_at DESC LIMIT ?",
                              (task_id, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM uaa_tool_audit ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [{
            "eventId": row["event_id"], "taskId": row["task_id"], "agentId": row["agent_id"],
            "eventType": row["event_type"], "operation": row["operation"], "jobId": row["job_id"],
            "status": row["status"], "createdAt": row["created_at"], "metadata": json.loads(row["metadata_json"]),
        } for row in rows]
    finally:
        db.close()
