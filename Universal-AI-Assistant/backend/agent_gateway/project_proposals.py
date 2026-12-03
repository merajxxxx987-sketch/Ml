"""Owner-reviewed, hash-guarded project file edit proposals.

Agents and clients can submit a proposed replacement, but only the authenticated
owner can approve it. Approval is single-use, expires, and refuses stale base hashes.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import project_store

PROPOSAL_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_PROPOSAL_BYTES = project_store.MAX_FILE_BYTES
EXPIRY_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    return value.isoformat()


def _db_path() -> str:
    return os.getenv("UAA_PROJECT_PROPOSAL_DB_PATH", os.getenv("UAA_PROJECT_DB_PATH", "/data/uaa-projects.sqlite3"))


def _connect() -> sqlite3.Connection:
    raw = _db_path()
    if raw != ":memory:":
        Path(raw).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS project_edit_proposals (
            proposal_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            path TEXT NOT NULL,
            base_sha256 TEXT NOT NULL,
            proposed_sha256 TEXT NOT NULL,
            proposed_content BLOB NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','stale','expired')),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            decided_at TEXT
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS project_proposals_owner_idx ON project_edit_proposals(project_id, actor_id, workspace_id, created_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS project_proposal_events (
        event_id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL, project_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, workspace_id TEXT NOT NULL, event_type TEXT NOT NULL,
        path TEXT NOT NULL, base_sha256 TEXT NOT NULL, proposed_sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS project_proposal_events_owner_idx ON project_proposal_events(project_id,actor_id,workspace_id,created_at)")
    if raw != ":memory:":
        try:
            os.chmod(raw, 0o600)
        except OSError:
            pass
    return db


def _current_file(project_id: str, actor_id: str, workspace_id: str, relative: str) -> tuple[Path, bytes]:
    project = project_store.get_project(project_id, actor_id, workspace_id)
    if relative not in project_store._TEMPLATES[project["templateId"]]["files"]:
        raise KeyError("project_file_not_found")
    parts = relative.split("/")
    if not parts or any(part in ("", ".", "..") or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
        raise KeyError("project_file_not_found")
    root = project_store._root()
    project_dir = root / project_id
    if project_dir.is_symlink() or project_dir.resolve(strict=True).parent != root:
        raise RuntimeError("project_root_escape")
    target = project_dir.joinpath(*parts)
    if target.is_symlink():
        raise RuntimeError("project_file_symlink")
    resolved = target.resolve(strict=True)
    if not resolved.is_relative_to(project_dir.resolve(strict=True)) or not resolved.is_file():
        raise RuntimeError("project_file_invalid")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(resolved, flags)
    with os.fdopen(fd, "rb") as handle:
        current = handle.read(MAX_PROPOSAL_BYTES + 1)
    if len(current) > MAX_PROPOSAL_BYTES:
        raise RuntimeError("project_file_too_large")
    return resolved, current


def _record_event(db: sqlite3.Connection, proposal_id: str, project_id: str,
                  actor_id: str, workspace_id: str, event_type: str, path: str,
                  base_hash: str, proposed_hash: str) -> None:
    db.execute(
        """INSERT INTO project_proposal_events
        (event_id,proposal_id,project_id,actor_id,workspace_id,event_type,path,base_sha256,proposed_sha256,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (uuid.uuid4().hex, proposal_id, project_id, actor_id, workspace_id,
         event_type, path, base_hash, proposed_hash, _stamp(_now())),
    )


def list_proposal_events(project_id: str, actor_id: str, workspace_id: str, limit: int = 50) -> list[dict]:
    project_store.get_project(project_id, actor_id, workspace_id)
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("proposal_audit_limit_invalid")
    db = _connect()
    try:
        rows = db.execute(
            """SELECT proposal_id,event_type,path,base_sha256,proposed_sha256,created_at
            FROM project_proposal_events WHERE project_id=? AND actor_id=? AND workspace_id=?
            ORDER BY created_at DESC,event_id DESC LIMIT ?""",
            (project_id, actor_id, workspace_id, limit),
        ).fetchall()
        return [{"proposalId": row["proposal_id"], "event": row["event_type"], "path": row["path"],
                 "baseSha256": row["base_sha256"], "proposedSha256": row["proposed_sha256"],
                 "createdAt": row["created_at"]} for row in rows]
    finally:
        db.close()


def create_proposal(project_id: str, actor_id: str, workspace_id: str, relative: str, content: str) -> dict:
    if not isinstance(content, str):
        raise ValueError("proposal_content_invalid")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_PROPOSAL_BYTES:
        raise ValueError("proposal_content_too_large")
    _, current = _current_file(project_id, actor_id, workspace_id, relative)
    now = _now()
    proposal_id = uuid.uuid4().hex
    base_hash = hashlib.sha256(current).hexdigest()
    proposed_hash = hashlib.sha256(encoded).hexdigest()
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """INSERT INTO project_edit_proposals
            (proposal_id,project_id,actor_id,workspace_id,path,base_sha256,proposed_sha256,
             proposed_content,status,created_at,expires_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (proposal_id, project_id, actor_id, workspace_id, relative, base_hash,
             proposed_hash, encoded, "pending", _stamp(now), _stamp(now + timedelta(hours=EXPIRY_HOURS))),
        )
        _record_event(db, proposal_id, project_id, actor_id, workspace_id, "created", relative, base_hash, proposed_hash)
        db.commit()
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
    return {"proposalId": proposal_id, "projectId": project_id, "path": relative,
            "baseSha256": base_hash, "proposedSha256": proposed_hash,
            "preview": content, "status": "pending", "expiresAt": _stamp(now + timedelta(hours=EXPIRY_HOURS))}


def list_proposals(project_id: str, actor_id: str, workspace_id: str) -> list[dict]:
    project_store.get_project(project_id, actor_id, workspace_id)
    db = _connect()
    try:
        rows = db.execute(
            """SELECT proposal_id,path,base_sha256,proposed_sha256,status,created_at,expires_at
            FROM project_edit_proposals WHERE project_id=? AND actor_id=? AND workspace_id=?
            ORDER BY created_at DESC LIMIT 50""",
            (project_id, actor_id, workspace_id),
        ).fetchall()
        return [{"proposalId": row["proposal_id"], "path": row["path"],
                 "baseSha256": row["base_sha256"], "proposedSha256": row["proposed_sha256"],
                 "status": row["status"], "createdAt": row["created_at"], "expiresAt": row["expires_at"]}
                for row in rows]
    finally:
        db.close()



def get_proposal(project_id: str, proposal_id: str, actor_id: str, workspace_id: str) -> dict:
    if not isinstance(proposal_id, str) or not PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise KeyError("proposal_not_found")
    project_store.get_project(project_id, actor_id, workspace_id)
    db = _connect()
    try:
        row = db.execute(
            """SELECT proposal_id,path,base_sha256,proposed_sha256,proposed_content,status,created_at,expires_at
            FROM project_edit_proposals
            WHERE proposal_id=? AND project_id=? AND actor_id=? AND workspace_id=?""",
            (proposal_id, project_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            raise KeyError("proposal_not_found")
        return {"proposalId": row["proposal_id"], "projectId": project_id, "path": row["path"],
                "baseSha256": row["base_sha256"], "proposedSha256": row["proposed_sha256"],
                "preview": bytes(row["proposed_content"]).decode("utf-8", errors="strict"),
                "status": row["status"], "createdAt": row["created_at"], "expiresAt": row["expires_at"]}
    finally:
        db.close()


def approve_proposal(project_id: str, proposal_id: str, actor_id: str, workspace_id: str) -> dict:
    if not isinstance(proposal_id, str) or not PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise KeyError("proposal_not_found")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT * FROM project_edit_proposals
            WHERE proposal_id=? AND project_id=? AND actor_id=? AND workspace_id=?""",
            (proposal_id, project_id, actor_id, workspace_id),
        ).fetchone()
        if row is None:
            db.rollback()
            raise KeyError("proposal_not_found")
        if row["status"] != "pending":
            db.rollback()
            raise ValueError("proposal_not_pending")
        if _now() >= datetime.fromisoformat(row["expires_at"]):
            db.execute("UPDATE project_edit_proposals SET status='expired', decided_at=? WHERE proposal_id=?",
                       (_stamp(_now()), proposal_id))
            _record_event(db, proposal_id, project_id, actor_id, workspace_id, "expired", row["path"], row["base_sha256"], row["proposed_sha256"])
            db.commit()
            raise ValueError("proposal_expired")
        target, current = _current_file(project_id, actor_id, workspace_id, row["path"])
        if hashlib.sha256(current).hexdigest() != row["base_sha256"]:
            db.execute("UPDATE project_edit_proposals SET status='stale', decided_at=? WHERE proposal_id=?",
                       (_stamp(_now()), proposal_id))
            _record_event(db, proposal_id, project_id, actor_id, workspace_id, "stale", row["path"], row["base_sha256"], row["proposed_sha256"])
            db.commit()
            raise ValueError("proposal_stale_base")
        proposed = bytes(row["proposed_content"])
        if hashlib.sha256(proposed).hexdigest() != row["proposed_sha256"]:
            db.rollback()
            raise RuntimeError("proposal_integrity_failed")
        temp_path = target.with_name(target.name + ".uaa-" + uuid.uuid4().hex + ".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(temp_path, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(proposed)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
        except Exception:
            try:
                temp_path.unlink()
            except OSError:
                pass
            raise
        db.execute("UPDATE project_edit_proposals SET status='approved', decided_at=? WHERE proposal_id=?",
                   (_stamp(_now()), proposal_id))
        _record_event(db, proposal_id, project_id, actor_id, workspace_id, "approved", row["path"], row["base_sha256"], row["proposed_sha256"])
        db.commit()
        return {"proposalId": proposal_id, "projectId": project_id, "path": row["path"],
                "status": "approved", "sha256": row["proposed_sha256"]}
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()


def reject_proposal(project_id: str, proposal_id: str, actor_id: str, workspace_id: str) -> dict:
    if not isinstance(proposal_id, str) or not PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise KeyError("proposal_not_found")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute(
            """UPDATE project_edit_proposals SET status='rejected', decided_at=?
            WHERE proposal_id=? AND project_id=? AND actor_id=? AND workspace_id=? AND status='pending'""",
            (_stamp(_now()), proposal_id, project_id, actor_id, workspace_id),
        )
        if cursor.rowcount != 1:
            db.rollback()
            raise KeyError("proposal_not_found")
        row = db.execute("SELECT path,base_sha256,proposed_sha256 FROM project_edit_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
        _record_event(db, proposal_id, project_id, actor_id, workspace_id, "rejected", row["path"], row["base_sha256"], row["proposed_sha256"])
        db.commit()
        return {"proposalId": proposal_id, "status": "rejected"}
    finally:
        db.close()
