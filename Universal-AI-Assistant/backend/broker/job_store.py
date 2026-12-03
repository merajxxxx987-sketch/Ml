"""SQLite-backed broker primitives. Deliberately no HTTP routes or public auth bypass.

Only trusted backend code may call this module after validating a signed user session
and workspace membership. It never accepts client-supplied roles or filesystem paths.
"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
import hmac
import json
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

try:
    from .audit_log import AuditLog, _PostgresConnection, _postgres_url, psycopg, dict_row
except ImportError:  # Support direct imports in the broker's standalone test runner.
    from audit_log import AuditLog, _PostgresConnection, _postgres_url, psycopg, dict_row

Operation = Literal[
    "apk.inspect", "apk.decompile", "apk.decode_resources",
    "source.semgrep", "secrets.gitleaks", "filesystem.trivy",
]
ALLOWED_OPERATIONS = {
    "apk.inspect", "apk.decompile", "apk.decode_resources",
    "source.semgrep", "secrets.gitleaks", "filesystem.trivy",
}
ACTIVE = {"queued", "leased", "running"}
TERMINAL = {"succeeded", "failed", "cancelled"}


class BrokerError(Exception):
    """Base class for expected broker errors."""


class Conflict(BrokerError):
    pass


class NotFound(BrokerError):
    pass


class Unauthorized(BrokerError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Job:
    job_id: str
    actor_id: str
    workspace_id: str
    operation: str
    artifact_id: str
    input_sha256: str
    status: str
    attempt: int
    created_at: str
    updated_at: str
    result: dict[str, Any] | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class Lease:
    job: Job
    worker_id: str
    lease_token: str
    expires_at: str


class JobStore:
    """Durable queue primitives; identity and ACL checks belong in the trusted gateway."""

    def __init__(self, database: str | Path, *, max_attempts: int = 3):
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.database = str(database)
        self.max_attempts = max_attempts
        if not _postgres_url() and self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    actor_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    artifact_id TEXT NOT NULL,
                    input_sha256 TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt INTEGER NOT NULL DEFAULT 0,
                    worker_id TEXT,
                    lease_token_hash TEXT,
                    lease_expires_at TEXT,
                    result_json TEXT,
                    error_code TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(actor_id, workspace_id, idempotency_key)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS jobs_queue_idx ON jobs(status, created_at)")
            AuditLog.ensure_schema(db)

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
            raw.execute("PRAGMA foreign_keys = ON")
            db = raw
        try:
            if url:
                # Serialize claim/requeue/idempotency transitions across worker processes.
                db.execute("SELECT pg_advisory_xact_lock(hashtext('uaa-job-store'))")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _job(row: sqlite3.Row) -> Job:
        return Job(
            job_id=row["job_id"], actor_id=row["actor_id"],
            workspace_id=row["workspace_id"], operation=row["operation"],
            artifact_id=row["artifact_id"], input_sha256=row["input_sha256"],
            status=row["status"], attempt=row["attempt"],
            created_at=row["created_at"], updated_at=row["updated_at"],
            result=json.loads(row["result_json"]) if row["result_json"] else None,
            error_code=row["error_code"],
        )

    def create_job(
        self, *, actor_id: str, workspace_id: str, operation: str,
        artifact_id: str, input_sha256: str, idempotency_key: str,
    ) -> Job:
        # actor_id/workspace_id must be derived by a trusted gateway, never request headers.
        if not all(isinstance(v, str) and v.strip() for v in
                   (actor_id, workspace_id, artifact_id, idempotency_key)):
            raise ValueError("actor, workspace, artifact and idempotency key are required")
        if len(actor_id) > 256 or len(workspace_id) > 256:
            raise ValueError("actor or workspace identifier exceeds 256 characters")
        if operation not in ALLOWED_OPERATIONS:
            raise ValueError("operation is not allowlisted")
        if len(idempotency_key) > 128 or len(artifact_id) > 256:
            raise ValueError("identifier exceeds allowed length")
        if not isinstance(input_sha256, str) or len(input_sha256) != 64 or any(
                char not in "0123456789abcdef" for char in input_sha256.lower()):
            raise ValueError("input_sha256 must be a SHA-256 hex digest")
        input_sha256 = input_sha256.lower()
        now = _iso(_now())
        job_id = str(uuid.uuid4())
        with self._connect() as db:
            existing = db.execute(
                "SELECT * FROM jobs WHERE actor_id=? AND workspace_id=? AND idempotency_key=?",
                (actor_id, workspace_id, idempotency_key),
            ).fetchone()
            if existing:
                same = (existing["operation"] == operation and
                        existing["artifact_id"] == artifact_id and
                        hmac.compare_digest(existing["input_sha256"], input_sha256))
                if not same:
                    raise Conflict("idempotency key was already used with different job input")
                return self._job(existing)
            db.execute("""
                INSERT INTO jobs(job_id, actor_id, workspace_id, operation, artifact_id,
                    input_sha256, idempotency_key, status, created_at, updated_at)
                VALUES(?,?,?,?,?,?,?,'queued',?,?)
            """, (job_id, actor_id, workspace_id, operation, artifact_id,
                  input_sha256.lower(), idempotency_key, now, now))
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.created", actor_id=actor_id, workspace_id=workspace_id,
                resource_id=job_id, details={"operation": operation, "artifact_id": artifact_id,
                                             "input_sha256": input_sha256})
            return self._job(row)

    def claim_next(self, *, worker_id: str, lease_seconds: int = 90) -> Lease | None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("valid worker_id is required")
        if not 5 <= lease_seconds <= 600:
            raise ValueError("lease_seconds must be between 5 and 600")
        now = _now()
        now_s = _iso(now)
        expiry = _iso(now + timedelta(seconds=lease_seconds))
        token = secrets.token_urlsafe(32)
        with self._connect() as db:
            # Expired leases are re-queued; max attempts prevents endless poison jobs.
            expired = db.execute(
                "SELECT job_id, actor_id, workspace_id, attempt FROM jobs WHERE status IN ('leased','running') AND lease_expires_at < ?",
                (now_s,),
            ).fetchall()
            for row in expired:
                next_status = "failed" if row["attempt"] >= self.max_attempts else "queued"
                db.execute("""
                    UPDATE jobs SET status=?, worker_id=NULL, lease_token_hash=NULL,
                        lease_expires_at=NULL, error_code=?, updated_at=? WHERE job_id=?
                """, (next_status, "lease_expired" if next_status == "failed" else None,
                      now_s, row["job_id"]))
                AuditLog.append_in_transaction(
                    db, event_type="job.lease_expired", actor_id=row["actor_id"],
                    workspace_id=row["workspace_id"], resource_id=row["job_id"],
                    details={"attempt": row["attempt"], "next_status": next_status})
            row = db.execute(
                "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at, job_id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            attempt = row["attempt"] + 1
            db.execute("""
                UPDATE jobs SET status='leased', attempt=?, worker_id=?,
                    lease_token_hash=?, lease_expires_at=?, updated_at=?
                WHERE job_id=? AND status='queued'
            """, (attempt, worker_id, _token_hash(token), expiry, now_s, row["job_id"]))
            claimed = db.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.leased", actor_id=claimed["actor_id"],
                workspace_id=claimed["workspace_id"], resource_id=claimed["job_id"],
                details={"worker_id": worker_id, "attempt": attempt, "expires_at": expiry})
            return Lease(self._job(claimed), worker_id, token, expiry)

    def renew_lease(self, *, job_id: str, worker_id: str,
                    lease_token: str, lease_seconds: int = 90) -> Lease:
        """Extend an active worker lease without changing its opaque token."""
        if not 5 <= lease_seconds <= 600:
            raise ValueError("lease_seconds must be between 5 and 600")
        now = _now()
        now_s = _iso(now)
        expiry = _iso(now + timedelta(seconds=lease_seconds))
        with self._connect() as db:
            row = self._authorized_lease(db, job_id, worker_id, lease_token)
            db.execute(
                "UPDATE jobs SET lease_expires_at=?, updated_at=? WHERE job_id=?",
                (expiry, now_s, job_id),
            )
            updated = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.heartbeat", actor_id=row["actor_id"],
                workspace_id=row["workspace_id"], resource_id=job_id,
                details={"worker_id": worker_id, "expires_at": expiry},
            )
            return Lease(self._job(updated), worker_id, lease_token, expiry)

    def mark_running(self, *, job_id: str, worker_id: str, lease_token: str) -> Job:
        return self._transition_worker(job_id, worker_id, lease_token, "running")

    def complete(self, *, job_id: str, worker_id: str, lease_token: str,
                 result: dict[str, Any]) -> Job:
        if not isinstance(result, dict):
            raise ValueError("result must be an object")
        try:
            encoded = json.dumps(result, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("result must contain only finite JSON values") from exc
        if len(encoded.encode("utf-8")) > 256 * 1024:
            raise ValueError("result exceeds 256 KiB")
        return self._finish_worker(job_id, worker_id, lease_token, "succeeded", encoded, None)

    def fail(self, *, job_id: str, worker_id: str, lease_token: str,
             error_code: str) -> Job:
        if not isinstance(error_code, str) or not error_code.strip() or len(error_code) > 100:
            raise ValueError("invalid error_code")
        return self._finish_worker(job_id, worker_id, lease_token, "failed", None, error_code)

    def _authorized_lease(self, db: sqlite3.Connection, job_id: str,
                          worker_id: str, lease_token: str) -> sqlite3.Row:
        if not all(isinstance(value, str) and value for value in (job_id, worker_id, lease_token)):
            raise Unauthorized("worker lease identity is invalid")
        row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            raise NotFound("job not found")
        valid = (row["worker_id"] == worker_id and row["lease_token_hash"] is not None
                 and hmac.compare_digest(row["lease_token_hash"], _token_hash(lease_token))
                 and row["status"] in {"leased", "running"}
                 and row["lease_expires_at"] is not None
                 and row["lease_expires_at"] > _iso(_now()))
        if not valid:
            raise Unauthorized("worker lease is invalid, expired or no longer active")
        return row

    def _transition_worker(self, job_id: str, worker_id: str,
                           lease_token: str, status: str) -> Job:
        if status != "running":
            raise ValueError("workers may only transition a leased job to running")
        with self._connect() as db:
            row = self._authorized_lease(db, job_id, worker_id, lease_token)
            if row["status"] != "leased":
                raise Conflict("job can enter running state only once from leased")
            now = _iso(_now())
            changed = db.execute(
                "UPDATE jobs SET status='running', updated_at=? WHERE job_id=? AND status='leased'",
                (now, job_id),
            ).rowcount
            if changed != 1:
                raise Conflict("job state changed before worker start")
            updated = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.started", actor_id=updated["actor_id"],
                workspace_id=updated["workspace_id"], resource_id=job_id,
                details={"worker_id": worker_id})
            return self._job(updated)

    def _finish_worker(self, job_id: str, worker_id: str, lease_token: str,
                       status: str, result_json: str | None, error_code: str | None) -> Job:
        with self._connect() as db:
            row = self._authorized_lease(db, job_id, worker_id, lease_token)
            if row["status"] != "running":
                raise Conflict("worker may finish a job only after it has entered running state")
            now = _iso(_now())
            db.execute("""
                UPDATE jobs SET status=?, result_json=?, error_code=?,
                    worker_id=NULL, lease_token_hash=NULL, lease_expires_at=NULL, updated_at=?
                WHERE job_id=?
            """, (status, result_json, error_code, now, job_id))
            updated = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.succeeded" if status == "succeeded" else "job.failed",
                actor_id=updated["actor_id"], workspace_id=updated["workspace_id"],
                resource_id=job_id, details={"error_code": error_code})
            return self._job(updated)

    def cancel(self, *, job_id: str, actor_id: str) -> Job:
        # The gateway must first authorize actor_id against the workspace ACL.
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise NotFound("job not found")
            if not hmac.compare_digest(row["actor_id"], actor_id):
                raise Unauthorized("actor does not own this job")
            if row["status"] in TERMINAL:
                return self._job(row)
            now = _iso(_now())
            db.execute("""
                UPDATE jobs SET status='cancelled', worker_id=NULL,
                    lease_token_hash=NULL, lease_expires_at=NULL, updated_at=?
                WHERE job_id=?
            """, (now, job_id))
            updated = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            AuditLog.append_in_transaction(
                db, event_type="job.cancelled", actor_id=updated["actor_id"],
                workspace_id=updated["workspace_id"], resource_id=job_id, details={})
            return self._job(updated)


    def list_jobs(self, *, actor_id: str, workspace_id: str, limit: int = 50) -> list[Job]:
        """List bounded job metadata for the exact owner/workspace pair."""
        if not isinstance(actor_id, str) or not actor_id.strip() or not isinstance(workspace_id, str) or not workspace_id.strip():
            raise ValueError("actor and workspace are required")
        if not 1 <= limit <= 100:
            raise ValueError("job list limit must be between 1 and 100")
        with self._connect() as db:
            rows = db.execute("""
                SELECT * FROM jobs WHERE actor_id=? AND workspace_id=?
                ORDER BY updated_at DESC, job_id DESC LIMIT ?
            """, (actor_id, workspace_id, limit)).fetchall()
        return [self._job(row) for row in rows]

    def has_active_artifact_job(self, *, actor_id: str, workspace_id: str,
                                artifact_id: str) -> bool:
        """Return whether this exact owner/workspace has a live job using the artifact."""
        if (not isinstance(actor_id, str) or not actor_id.strip() or
                not isinstance(workspace_id, str) or not workspace_id.strip() or
                not isinstance(artifact_id, str) or not artifact_id.strip()):
            raise ValueError("actor, workspace and artifact are required")
        with self._connect() as db:
            row = db.execute("""
                SELECT 1 FROM jobs
                WHERE actor_id=? AND workspace_id=? AND artifact_id=?
                  AND status IN ('queued','leased','running')
                LIMIT 1
            """, (actor_id, workspace_id, artifact_id)).fetchone()
        return row is not None

    def get_job(self, *, job_id: str, actor_id: str) -> Job:
        # The gateway must enforce workspace membership before exposing job details.
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise NotFound("job not found")
            if not hmac.compare_digest(row["actor_id"], actor_id):
                raise Unauthorized("actor does not own this job")
            return self._job(row)
