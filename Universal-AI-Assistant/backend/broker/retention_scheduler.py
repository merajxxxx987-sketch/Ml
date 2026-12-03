"""Trusted, single-runner wrapper for bounded artifact-retention cleanup."""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

try:
    from .artifact_store import ArtifactStore
except ImportError:  # Support the broker's standalone unittest runner.
    from artifact_store import ArtifactStore


class RetentionLeaseLost(RuntimeError):
    """Raised when this scheduler no longer owns the cleanup lease."""


@dataclass(frozen=True)
class RetentionRunSummary:
    acquired: bool
    batches: int
    deleted_count: int
    artifact_ids: tuple[str, ...]


class RetentionScheduler:
    """Run bounded cleanup batches under a durable SQLite or PostgreSQL lease.

    In managed mode lease operations use ArtifactStore._connect(), selecting
    PostgreSQL and its transaction-scoped advisory lock.
    """

    def __init__(self, store: ArtifactStore, *, batch_size: int = 100,
                 lease_seconds: int = 900):
        if not 1 <= batch_size <= 1000:
            raise ValueError("batch size must be between 1 and 1000")
        if not 30 <= lease_seconds <= 3600:
            raise ValueError("lease must be between 30 and 3600 seconds")
        self.store = store
        self.batch_size = batch_size
        self.lease_seconds = lease_seconds
        with self.store._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS artifact_retention_lock (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                    owner_token TEXT,
                    lease_until TEXT NOT NULL
                )
            """)
            db.execute("""
                INSERT INTO artifact_retention_lock(singleton, owner_token, lease_until)
                VALUES (1, NULL, ?)
                ON CONFLICT(singleton) DO NOTHING
            """, (self._utcnow().isoformat(),))

    @staticmethod
    def _utcnow() -> datetime:
        return datetime.now(timezone.utc)

    def _acquire(self, token: str) -> bool:
        now = self._utcnow()
        until = (now + timedelta(seconds=self.lease_seconds)).isoformat()
        with self.store._connect() as db:
            cursor = db.execute("""
                INSERT INTO artifact_retention_lock(singleton, owner_token, lease_until)
                VALUES (1, ?, ?)
                ON CONFLICT(singleton) DO UPDATE SET
                    owner_token=excluded.owner_token,
                    lease_until=excluded.lease_until
                WHERE artifact_retention_lock.lease_until <= ?
            """, (token, until, now.isoformat()))
            return cursor.rowcount == 1

    def _renew(self, token: str) -> bool:
        now = self._utcnow()
        until = (now + timedelta(seconds=self.lease_seconds)).isoformat()
        with self.store._connect() as db:
            cursor = db.execute("""
                UPDATE artifact_retention_lock SET lease_until=?
                WHERE singleton=1 AND owner_token=? AND lease_until > ?
            """, (until, token, now.isoformat()))
            return cursor.rowcount == 1

    def _release(self, token: str) -> None:
        now = self._utcnow().isoformat()
        with self.store._connect() as db:
            db.execute("""
                UPDATE artifact_retention_lock
                SET owner_token=NULL, lease_until=?
                WHERE singleton=1 AND owner_token=?
            """, (now, token))

    def run(self, *, now: datetime | None = None,
            max_batches: int = 10) -> RetentionRunSummary:
        """Process at most max_batches; expired leases permit safe crash recovery."""
        if not 1 <= max_batches <= 100:
            raise ValueError("max_batches must be between 1 and 100")
        purge_time = now or self._utcnow()
        if purge_time.tzinfo is None:
            raise ValueError("purge time must include a timezone")
        token = secrets.token_urlsafe(32)
        if not self._acquire(token):
            return RetentionRunSummary(False, 0, 0, ())

        batches = 0
        removed: list[str] = []
        try:
            for _ in range(max_batches):
                if not self._renew(token):
                    raise RetentionLeaseLost("retention scheduler lease was lost")
                batch = self.store.purge_expired(now=purge_time, limit=self.batch_size)
                batches += 1
                removed.extend(batch)
                if len(batch) < self.batch_size:
                    break
            return RetentionRunSummary(True, batches, len(removed), tuple(removed))
        finally:
            self._release(token)


def main() -> None:
    """Run one bounded retention pass; invoke from a trusted external scheduler."""
    import json
    import os

    try:
        from .artifact_store import ArtifactStore
    except ImportError:
        from artifact_store import ArtifactStore

    store = ArtifactStore(
        os.getenv("UAA_ARTIFACT_ROOT", "/data/uaa-artifacts"),
        os.getenv("UAA_ARTIFACT_DB_PATH", "/data/uaa-artifacts.sqlite3"),
        retention_days=int(os.getenv("UAA_ARTIFACT_RETENTION_DAYS", "30")),
    )
    scheduler = RetentionScheduler(
        store,
        batch_size=int(os.getenv("UAA_RETENTION_BATCH_SIZE", "100")),
        lease_seconds=int(os.getenv("UAA_RETENTION_LEASE_SECONDS", "900")),
    )
    result = scheduler.run(max_batches=int(os.getenv("UAA_RETENTION_MAX_BATCHES", "10")))
    print(json.dumps({
        "acquired": result.acquired,
        "batches": result.batches,
        "deleted_count": result.deleted_count,
        "artifact_ids": list(result.artifact_ids),
    }, separators=(",", ":")))


if __name__ == "__main__":
    main()
