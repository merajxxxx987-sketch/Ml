from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException

import github_bridge

PROPOSAL_TTL_HOURS = 24
MAX_PROPOSAL_BYTES = 64_000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _database():
    if os.getenv("UAA_DATABASE_URL", "").strip():
        return _postgres_database()
    raw_path = os.getenv("UAA_GITHUB_PROPOSALS_DB_PATH", "/data/uaa-github-proposals.sqlite3")
    path = Path(raw_path)
    if raw_path != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw_path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    if raw_path != ":memory:":
        os.chmod(raw_path, 0o600)
    db.execute("""
        CREATE TABLE IF NOT EXISTS github_change_proposals (
            proposal_id TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            content TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            message TEXT NOT NULL,
            base_sha TEXT,
            status TEXT NOT NULL CHECK(status IN
                ('pending','approving','approved','rejected','expired','conflict','failed')),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            decided_at TEXT,
            previewed_at TEXT,
            commit_sha TEXT
        )
    """)
    columns = {row["name"] for row in db.execute("PRAGMA table_info(github_change_proposals)").fetchall()}
    if "previewed_at" not in columns:
        db.execute("ALTER TABLE github_change_proposals ADD COLUMN previewed_at TEXT")
    return db


def _validate(path: str, content: str, message: str) -> str:
    if not isinstance(path, str) or not path.strip():
        raise HTTPException(status_code=400, detail="A project-relative file path is required.")
    path = github_bridge.validate_project_path(path)
    if not isinstance(content, str):
        raise HTTPException(status_code=400, detail="Proposal content must be valid text.")
    try:
        content_size = len(content.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise HTTPException(status_code=400, detail="Proposal content contains invalid Unicode text.") from error
    if content_size > MAX_PROPOSAL_BYTES:
        raise HTTPException(status_code=413, detail="Owner-reviewed proposals are limited to 64 KB so the complete change can be previewed in the app.")
    if not content.strip() or chr(0) in content:
        raise HTTPException(status_code=400, detail="Proposal content must be non-empty text without NUL characters.")
    if not isinstance(message, str) or not message.strip() or len(message) > 160:
        raise HTTPException(status_code=400, detail="A concise commit message is required.")
    try:
        message.encode("utf-8")
    except UnicodeEncodeError as error:
        raise HTTPException(status_code=400, detail="Commit message contains invalid Unicode text.") from error
    if any(ord(character) < 32 and character not in (chr(9),) for character in message):
        raise HTTPException(status_code=400, detail="Commit message contains unsupported control characters.")
    if any(pattern.search(content) for pattern in github_bridge.SECRET_PATTERNS):
        raise HTTPException(status_code=400, detail="Potential credential material was detected; the proposal was blocked.")
    import hashlib
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


async def create(path: str, content: str, message: str) -> dict:
    digest = _validate(path, content, message)
    base_sha = None
    try:
        current = await github_bridge.read_file(path)
        base_sha = current.get("sha")
    except HTTPException as error:
        if error.status_code != 404:
            raise
    proposal_id = uuid.uuid4().hex
    created = _now()
    expires = created + timedelta(hours=PROPOSAL_TTL_HOURS)
    db = _database()
    try:
        db.execute("""
            INSERT INTO github_change_proposals
            (proposal_id,path,content,content_sha256,message,base_sha,status,created_at,expires_at)
            VALUES(?,?,?,?,?,?,'pending',?,?)
        """, (proposal_id, path, content, digest, message.strip(), base_sha,
              created.isoformat(), expires.isoformat()))
    finally:
        db.close()
    return {
        "proposalId": proposal_id, "path": path, "contentSha256": digest,
        "baseSha": base_sha, "status": "pending", "createdAt": created.isoformat(),
        "expiresAt": expires.isoformat(), "preview": content[:600],
    }


def list_pending() -> dict:
    db = _database()
    try:
        now = _now().isoformat()
        db.execute("""
            UPDATE github_change_proposals SET status='expired', decided_at=?
            WHERE status='pending' AND expires_at <= ?
        """, (now, now))
        rows = db.execute("""
            SELECT proposal_id,path,content_sha256,message,status,created_at,expires_at,commit_sha
            FROM github_change_proposals ORDER BY created_at DESC LIMIT 100
        """).fetchall()
        return {"proposals": [{
            "proposalId": row["proposal_id"], "path": row["path"],
            "contentSha256": row["content_sha256"], "message": row["message"],
            "status": row["status"], "createdAt": row["created_at"],
            "expiresAt": row["expires_at"], "commitSha": row["commit_sha"],
        } for row in rows]}
    finally:
        db.close()


def _validate_proposal_id(proposal_id: str) -> str:
    if not isinstance(proposal_id, str) or len(proposal_id) != 32 or any(c not in "0123456789abcdef" for c in proposal_id):
        raise HTTPException(status_code=400, detail="Proposal ID is invalid.")
    return proposal_id


def _read_proposal(proposal_id: str) -> dict:
    _validate_proposal_id(proposal_id)
    db = _database()
    try:
        row = db.execute("SELECT * FROM github_change_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="GitHub change proposal was not found.")
        return {
            "proposalId": row["proposal_id"], "path": row["path"],
            "content": row["content"], "contentSha256": row["content_sha256"],
            "message": row["message"], "baseSha": row["base_sha"],
            "status": row["status"], "createdAt": row["created_at"],
            "expiresAt": row["expires_at"], "previewedAt": row["previewed_at"],
            "commitSha": row["commit_sha"],
        }
    finally:
        db.close()


def get(proposal_id: str) -> dict:
    _validate_proposal_id(proposal_id)
    now = _now().isoformat()
    db = _database()
    try:
        db.execute("""
            UPDATE github_change_proposals SET previewed_at=?
            WHERE proposal_id=? AND status='pending' AND expires_at>? AND previewed_at IS NULL
        """, (now, proposal_id, now))
    finally:
        db.close()
    return _read_proposal(proposal_id)


async def approve(proposal_id: str) -> dict:
    proposal = _read_proposal(proposal_id)
    if not proposal.get("previewedAt"):
        raise HTTPException(status_code=409, detail="Open the complete proposal preview before approving this change.")
    if _validate(proposal["path"], proposal["content"], proposal["message"]) != proposal["contentSha256"]:
        raise HTTPException(status_code=409, detail="Stored proposal integrity verification failed.")
    now = _now().isoformat()
    db = _database()
    try:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute("""
            UPDATE github_change_proposals SET status='approving'
            WHERE proposal_id=? AND status='pending' AND expires_at > ?
        """, (proposal_id, now)).rowcount
        if changed != 1:
            row = db.execute("SELECT status,expires_at FROM github_change_proposals WHERE proposal_id=?",
                             (proposal_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="GitHub change proposal was not found.")
            if row["status"] == "pending":
                db.execute("UPDATE github_change_proposals SET status='expired', decided_at=? WHERE proposal_id=?",
                           (now, proposal_id))
                raise HTTPException(status_code=410, detail="This proposal expired; create a new proposal to continue.")
            raise HTTPException(status_code=409, detail="This proposal is no longer pending approval.")
        db.commit()
    finally:
        db.close()

    try:
        current_sha = None
        try:
            current_sha = (await github_bridge.read_file(proposal["path"])).get("sha")
        except HTTPException as error:
            if error.status_code != 404:
                raise
        if current_sha != proposal["baseSha"]:
            raise HTTPException(status_code=409, detail="The GitHub file changed after this proposal was created. Review and create a fresh proposal.")
        result = await github_bridge.write_file(
            proposal["path"], proposal["content"], proposal["message"],
            expected_sha=proposal["baseSha"], enforce_expected=True,
        )
        db = _database()
        try:
            db.execute("""
                UPDATE github_change_proposals SET status='approved', decided_at=?, commit_sha=?
                WHERE proposal_id=? AND status='approving'
            """, (_now().isoformat(), result.get("commitSha"), proposal_id))
        finally:
            db.close()
        return {"proposalId": proposal_id, "status": "approved", "commitSha": result.get("commitSha"),
                "path": proposal["path"], "branch": result.get("branch")}
    except HTTPException as error:
        db = _database()
        try:
            status = "conflict" if error.status_code == 409 else "failed"
            db.execute("""
                UPDATE github_change_proposals SET status=?, decided_at=?
                WHERE proposal_id=? AND status='approving'
            """, (status, _now().isoformat(), proposal_id))
        finally:
            db.close()
        raise
    except Exception:
        db = _database()
        try:
            db.execute("""
                UPDATE github_change_proposals SET status='failed', decided_at=?
                WHERE proposal_id=? AND status='approving'
            """, (_now().isoformat(), proposal_id))
        finally:
            db.close()
        raise


def reject(proposal_id: str) -> dict:
    now = _now().isoformat()
    db = _database()
    try:
        changed = db.execute("""
            UPDATE github_change_proposals SET status='rejected', decided_at=?
            WHERE proposal_id=? AND status='pending' AND expires_at > ?
        """, (now, proposal_id, now)).rowcount
        if changed != 1:
            raise HTTPException(status_code=409, detail="This proposal is missing, expired or no longer pending.")
        return {"proposalId": proposal_id, "status": "rejected"}
    finally:
        db.close()

class _PostgresProposalConnection:
    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql, parameters=()):
        normalized = sql.replace("BEGIN IMMEDIATE", "BEGIN").replace("?", "%s")
        return self._connection.execute(normalized, parameters)

    def commit(self):
        return self._connection.commit()

    def rollback(self):
        return self._connection.rollback()

    def close(self):
        return self._connection.close()


def _postgres_database():
    import psycopg
    from psycopg.rows import dict_row

    dsn = os.getenv("UAA_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("UAA_DATABASE_URL must be a PostgreSQL connection URL.")
    connection = psycopg.connect(dsn, connect_timeout=5, autocommit=True, row_factory=dict_row)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS github_change_proposals (
            proposal_id TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            content TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            message TEXT NOT NULL,
            base_sha TEXT,
            status TEXT NOT NULL CHECK(status IN
                ('pending','approving','approved','rejected','expired','conflict','failed')),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            decided_at TEXT,
            previewed_at TEXT,
            commit_sha TEXT
        )
    """)
    connection.execute("ALTER TABLE github_change_proposals ADD COLUMN IF NOT EXISTS previewed_at TEXT")
    connection.execute("CREATE INDEX IF NOT EXISTS uaa_github_proposals_created ON github_change_proposals(created_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS uaa_github_proposals_expiry ON github_change_proposals(status,expires_at)")
    return _PostgresProposalConnection(connection)

