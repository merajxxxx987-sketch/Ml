"""Private persistent records for bounded multi-agent team runs.

This store persists run state and results, not prompts or provider credentials.
The gateway deployment must mount UAA_TEAM_RUN_DB_PATH on private persistent storage
and run a single gateway process until a shared Postgres-backed executor is configured.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ACTIVE = {"queued", "running", "cancel_requested"}
TERMINAL = {"completed", "failed", "cancelled", "interrupted"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    raw = os.getenv("UAA_TEAM_RUN_DB_PATH", "/data/uaa-team-runs.sqlite3")
    path = Path(raw)
    if raw != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS team_runs (
            run_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            goal TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN
                ('queued','running','cancel_requested','completed','failed','cancelled','interrupted')),
            current_task_id TEXT,
            report_json TEXT,
            error_code TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS team_run_events (
            event_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES team_runs(run_id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS team_run_actor_time ON team_runs(actor_id, workspace_id, created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS team_run_events_time ON team_run_events(run_id, created_at)")
    if raw != ":memory:":
        try:
            os.chmod(path.parent, 0o700)
            os.chmod(raw, 0o600)
        except OSError:
            pass
    return db


def _event(db: sqlite3.Connection, run_id: str, event_type: str, payload: dict[str, Any] | None = None) -> None:
    db.execute(
        "INSERT INTO team_run_events(event_id,run_id,event_type,payload_json,created_at) VALUES(?,?,?,?,?)",
        (str(uuid.uuid4()), run_id, event_type,
         json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":"), allow_nan=False), _now()),
    )


def create_run(*, actor_id: str, workspace_id: str, goal: str) -> dict:
    if not actor_id or not workspace_id or not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
        raise ValueError("Invalid team run identity or goal.")
    run_id = uuid.uuid4().hex
    now = _now()
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        active = db.execute(
            "SELECT COUNT(*) FROM team_runs WHERE actor_id=? AND workspace_id=? AND status IN ('queued','running','cancel_requested')",
            (actor_id, workspace_id),
        ).fetchone()[0]
        if active >= 2:
            raise RuntimeError("team_run_capacity_reached")
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        db.execute(
            "DELETE FROM team_runs WHERE actor_id=? AND workspace_id=? AND status IN ('completed','failed','cancelled','interrupted') AND updated_at<?",
            (actor_id, workspace_id, cutoff),
        )
        db.execute("""
            INSERT INTO team_runs(run_id,actor_id,workspace_id,goal,status,created_at,updated_at)
            VALUES(?,?,?,?,'queued',?,?)
        """, (run_id, actor_id, workspace_id, goal, now, now))
        _event(db, run_id, "team.queued")
        db.commit()
        return get_run(run_id, actor_id, workspace_id)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def list_runs(actor_id: str, workspace_id: str, *, limit: int = 20) -> list[dict]:
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Team run history limit must be between 1 and 50.")
    db = _connect()
    try:
        rows = db.execute("""
            SELECT run_id,goal,status,current_task_id,error_code,created_at,updated_at
            FROM team_runs WHERE actor_id=? AND workspace_id=?
            ORDER BY created_at DESC LIMIT ?
        """, (actor_id, workspace_id, limit)).fetchall()
        return [{
            "runId": row["run_id"], "goal": row["goal"], "status": row["status"],
            "currentTaskId": row["current_task_id"], "errorCode": row["error_code"],
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
        } for row in rows]
    finally:
        db.close()


def get_run(run_id: str, actor_id: str, workspace_id: str) -> dict:
    db = _connect()
    try:
        row = db.execute(
            "SELECT * FROM team_runs WHERE run_id=? AND actor_id=? AND workspace_id=?",
            (run_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("team_run_not_found")
        return {
            "runId": row["run_id"], "goal": row["goal"], "status": row["status"],
            "currentTaskId": row["current_task_id"],
            "report": json.loads(row["report_json"]) if row["report_json"] else None,
            "errorCode": row["error_code"], "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
    finally:
        db.close()


def list_events(run_id: str, actor_id: str, workspace_id: str, *, limit: int = 100) -> list[dict]:
    # Authorize the parent record before returning any event data.
    get_run(run_id, actor_id, workspace_id)
    db = _connect()
    try:
        rows = db.execute(
            "SELECT event_type,payload_json,created_at FROM team_run_events WHERE run_id=? ORDER BY created_at,event_id LIMIT ?",
            (run_id, min(max(limit, 1), 200)),
        ).fetchall()
        return [{"eventType": row["event_type"], "payload": json.loads(row["payload_json"]),
                 "createdAt": row["created_at"]} for row in rows]
    finally:
        db.close()


def mark_running(run_id: str, actor_id: str, workspace_id: str) -> bool:
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute("""
            UPDATE team_runs SET status='running',updated_at=?
            WHERE run_id=? AND actor_id=? AND workspace_id=? AND status='queued'
        """, (_now(), run_id, actor_id, workspace_id)).rowcount
        if changed:
            _event(db, run_id, "team.started")
        db.commit()
        return changed == 1
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def update_task(run_id: str, actor_id: str, workspace_id: str, task_id: str, status: str) -> None:
    if status not in {"running", "completed", "failed", "blocked"}:
        raise ValueError("Invalid team task status.")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status FROM team_runs WHERE run_id=? AND actor_id=? AND workspace_id=?",
            (run_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("team_run_not_found")
        if row["status"] in TERMINAL or row["status"] == "cancel_requested":
            db.commit()
            return
        db.execute("UPDATE team_runs SET current_task_id=?,updated_at=? WHERE run_id=?",
                   (task_id if status == "running" else None, _now(), run_id))
        _event(db, run_id, "team.task." + status, {"taskId": task_id})
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def request_cancel(run_id: str, actor_id: str, workspace_id: str) -> dict:
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status FROM team_runs WHERE run_id=? AND actor_id=? AND workspace_id=?",
            (run_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("team_run_not_found")
        status = row["status"]
        if status in ACTIVE and status != "cancel_requested":
            db.execute("UPDATE team_runs SET status='cancel_requested',updated_at=? WHERE run_id=?",
                       (_now(), run_id))
            _event(db, run_id, "team.cancel_requested")
            status = "cancel_requested"
        db.commit()
        return get_run(run_id, actor_id, workspace_id)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def is_cancel_requested(run_id: str) -> bool:
    db = _connect()
    try:
        row = db.execute("SELECT status FROM team_runs WHERE run_id=?", (run_id,)).fetchone()
        return row is None or row["status"] == "cancel_requested"
    finally:
        db.close()


def finish_run(run_id: str, actor_id: str, workspace_id: str, report: dict) -> None:
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > 512 * 1024:
        raise ValueError("Team report exceeds the persistence limit.")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status FROM team_runs WHERE run_id=? AND actor_id=? AND workspace_id=?",
            (run_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("team_run_not_found")
        if row["status"] in TERMINAL:
            db.commit()
            return
        if row["status"] == "cancel_requested":
            db.execute("UPDATE team_runs SET status='cancelled',current_task_id=NULL,updated_at=? WHERE run_id=?",
                       (_now(), run_id))
            _event(db, run_id, "team.cancelled")
        else:
            completed = report.get("completed")
            total = report.get("total")
            review_status = report.get("reviewStatus")
            counts_valid = type(completed) is int and type(total) is int and total > 0 and 0 <= completed <= total
            all_tasks_completed = counts_valid and completed == total
            review_accepted = isinstance(review_status, str) and review_status in {"passed", "not-required"}
            final_status = "completed" if all_tasks_completed and review_accepted else "failed"
            error_code = None if final_status == "completed" else (
                "team_incomplete" if not all_tasks_completed else "review_not_approved"
            )
            db.execute("UPDATE team_runs SET status=?,current_task_id=NULL,report_json=?,error_code=?,updated_at=? WHERE run_id=?",
                       (final_status, encoded, error_code, _now(), run_id))
            _event(db, run_id, "team." + final_status, {"completed": completed if counts_valid else 0,
                                                        "total": total if counts_valid else 0,
                                                        "reviewStatus": review_status if isinstance(review_status, str) else "unknown",
                                                        "errorCode": error_code})
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def fail_run(run_id: str, actor_id: str, workspace_id: str, error_code: str) -> None:
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status FROM team_runs WHERE run_id=? AND actor_id=? AND workspace_id=?",
            (run_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("team_run_not_found")
        if row["status"] in TERMINAL:
            db.commit()
            return
        cancelled = row["status"] == "cancel_requested"
        status = "cancelled" if cancelled else "failed"
        db.execute("UPDATE team_runs SET status=?,current_task_id=NULL,error_code=?,updated_at=? WHERE run_id=?",
                   (status, error_code[:100], _now(), run_id))
        _event(db, run_id, "team." + status, {"errorCode": error_code[:100]})
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def mark_active_interrupted() -> int:
    """Single-process gateway startup recovery: never silently resume an in-flight provider call."""
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT run_id FROM team_runs WHERE status IN ('queued','running','cancel_requested')").fetchall()
        now = _now()
        for row in rows:
            db.execute("UPDATE team_runs SET status='interrupted',current_task_id=NULL,error_code='gateway_restarted',updated_at=? WHERE run_id=?",
                       (now, row["run_id"]))
            _event(db, row["run_id"], "team.interrupted", {"reason": "gateway_restarted"})
        db.commit()
        return len(rows)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
