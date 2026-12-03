"""Offline, digest-verified SQLite -> PostgreSQL/private-S3 migration helper.

Run during a maintenance window with all writers/workers stopped. Dry-run is the
default. This tool copies data; it never deletes or modifies the SQLite source.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
from pathlib import Path

try:
    from .audit_log import GENESIS, _PostgresConnection, _postgres_url, psycopg, dict_row
    from .artifact_store import ArtifactStore
    from .job_store import JobStore
except ImportError:
    from audit_log import GENESIS, _PostgresConnection, _postgres_url, psycopg, dict_row
    from artifact_store import ArtifactStore
    from job_store import JobStore


def _tables(source: sqlite3.Connection) -> set[str]:
    return {row["name"] for row in source.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _canonical(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _verify_source_audit(rows: list[sqlite3.Row]) -> None:
    previous = GENESIS
    for row in rows:
        payload = {
            "event_id": row["event_id"], "occurred_at": row["occurred_at"],
            "event_type": row["event_type"], "actor_id": row["actor_id"],
            "workspace_id": row["workspace_id"], "resource_id": row["resource_id"],
            "details_json": row["details_json"], "previous_hash": row["previous_hash"],
        }
        expected = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
        if row["previous_hash"] != previous or not hmac.compare_digest(row["event_hash"], expected):
            raise RuntimeError(f"source audit chain failed at sequence {row['sequence']}")
        previous = row["event_hash"]


def _safe_object_copy(store: ArtifactStore, source_root: Path, row: sqlite3.Row) -> tuple[int, str]:
    key = row["storage_key"]
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}\.(apk|zip)", key):
        raise RuntimeError(f"unsafe artifact storage key for {row['artifact_id']}")
    if source_root.is_symlink():
        raise RuntimeError("source artifact root must not be a symlink")
    root = source_root.resolve(strict=True)
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise RuntimeError("source artifact root permissions must be owner-only")
    path = root / key
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    scratch = None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError(f"artifact object is not a regular file: {row['artifact_id']}")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise RuntimeError(f"artifact object permissions are too broad: {row['artifact_id']}")
        scratch = tempfile.NamedTemporaryFile(mode="w+b", prefix=".uaa-migrate-", dir=store.root, delete=False)
        digest = hashlib.sha256()
        size = 0
        with os.fdopen(descriptor, "rb", closefd=False) as source:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                digest.update(chunk)
                scratch.write(chunk)
        scratch.flush()
        scratch.close()
        actual = digest.hexdigest()
        if size != row["size_bytes"] or not hmac.compare_digest(actual, row["sha256"]):
            raise RuntimeError(f"artifact digest/size mismatch: {row['artifact_id']}")
        store._s3.upload_file(scratch.name, store._bucket, key,
                              ExtraArgs={"Metadata": {"sha256": actual}})
        return size, actual
    finally:
        os.close(descriptor)
        if scratch is not None:
            try:
                scratch.close()
            finally:
                Path(scratch.name).unlink(missing_ok=True)


def _migrate_artifacts(source: sqlite3.Connection, store: ArtifactStore,
                       source_root: Path, apply: bool) -> int:
    if "artifacts" not in _tables(source):
        return 0
    rows = source.execute("SELECT * FROM artifacts ORDER BY created_at, artifact_id").fetchall()
    columns = {item["name"] for item in source.execute("PRAGMA table_info(artifacts)")}
    copied = 0
    for row in rows:
        deleted = str(row["storage_key"]).startswith("deleted:")
        if not deleted:
            _safe_object_copy(store, source_root, row) if apply else _verify_local_object(source_root, row)
            copied += 1
        if apply:
            with store._connect() as target:
                existing = target.execute("""
                    SELECT actor_id, workspace_id, kind, original_name, size_bytes,
                           sha256, storage_key, status, created_at
                    FROM artifacts WHERE artifact_id=?
                """, (row["artifact_id"],)).fetchone()
                if existing:
                    for field in ("actor_id", "workspace_id", "kind", "original_name",
                                  "size_bytes", "sha256", "storage_key", "status", "created_at"):
                        if existing[field] != row[field]:
                            raise RuntimeError(f"target artifact conflicts with source: {row['artifact_id']}")
                if "expires_at" in columns:
                    expires_at = row["expires_at"]
                else:
                    from datetime import datetime, timedelta, timezone
                    try:
                        created = datetime.fromisoformat(row["created_at"])
                        if created.tzinfo is None:
                            created = created.replace(tzinfo=timezone.utc)
                    except (TypeError, ValueError):
                        created = datetime.now(timezone.utc)
                    expires_at = (created + timedelta(days=30)).astimezone(timezone.utc).isoformat()
                target.execute("""
                    INSERT INTO artifacts(artifact_id, actor_id, workspace_id, kind, original_name,
                        storage_key, size_bytes, sha256, status, created_at, expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(artifact_id) DO NOTHING
                """, (row["artifact_id"], row["actor_id"], row["workspace_id"], row["kind"],
                      row["original_name"], row["storage_key"], row["size_bytes"], row["sha256"],
                      row["status"], row["created_at"], expires_at))
    # Scan leases are ephemeral credentials. They are intentionally not migrated;
    # quarantined artifacts must receive a fresh one-use lease after cutover.
    return len(rows)


def _verify_local_object(source_root: Path, row: sqlite3.Row) -> None:
    key = row["storage_key"]
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}\.(apk|zip)", key):
        raise RuntimeError(f"unsafe artifact storage key for {row['artifact_id']}")
    if source_root.is_symlink():
        raise RuntimeError("source artifact root must not be a symlink")
    root = source_root.resolve(strict=True)
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise RuntimeError("source artifact root permissions must be owner-only")
    descriptor = os.open(root / key, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError(f"artifact object is not a regular file: {row['artifact_id']}")
        digest = hashlib.sha256()
        size = 0
        with os.fdopen(descriptor, "rb", closefd=False) as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        if size != row["size_bytes"] or not hmac.compare_digest(digest.hexdigest(), row["sha256"]):
            raise RuntimeError(f"artifact digest/size mismatch: {row['artifact_id']}")
    finally:
        os.close(descriptor)


def _migrate_jobs(source: sqlite3.Connection, apply: bool) -> int:
    if "jobs" not in _tables(source):
        return 0
    rows = source.execute("SELECT * FROM jobs ORDER BY created_at, job_id").fetchall()
    if not apply:
        return len(rows)
    job_store = JobStore(":memory:")
    columns = ("job_id", "actor_id", "workspace_id", "operation", "artifact_id",
               "input_sha256", "idempotency_key", "status", "attempt", "worker_id",
               "lease_token_hash", "lease_expires_at", "result_json", "error_code",
               "created_at", "updated_at")
    for row in rows:
        with job_store._connect() as target:
            existing = target.execute("""
                SELECT job_id, actor_id, workspace_id, idempotency_key, operation, artifact_id, input_sha256
                FROM jobs WHERE job_id=? OR (actor_id=? AND workspace_id=? AND idempotency_key=?)
            """, (row["job_id"], row["actor_id"], row["workspace_id"], row["idempotency_key"])).fetchone()
            if existing:
                if any(existing[field] != row[field] for field in (
                        "job_id", "actor_id", "workspace_id", "idempotency_key",
                        "operation", "artifact_id", "input_sha256")):
                    raise RuntimeError(f"target job conflicts with source: {row['job_id']}")
                continue
            placeholders = ",".join("?" for _ in columns)
            values = {name: row[name] for name in columns}
            # Old worker leases cannot survive a maintenance-window migration.
            if values["status"] in {"leased", "running"}:
                values.update(status="queued", worker_id=None, lease_token_hash=None,
                              lease_expires_at=None, error_code=None)
            target.execute(f"INSERT INTO jobs({','.join(columns)}) VALUES({placeholders})",
                           tuple(values[name] for name in columns))
    return len(rows)


def _migrate_audit(source: sqlite3.Connection, source_name: str, apply: bool) -> int:
    if "audit_events" not in _tables(source):
        return 0
    rows = source.execute("SELECT * FROM audit_events ORDER BY sequence").fetchall()
    _verify_source_audit(rows)
    if not apply:
        return len(rows)
    with psycopg.connect(_postgres_url(), row_factory=dict_row, connect_timeout=5) as raw:
        target = _PostgresConnection(raw)
        target.execute("SELECT pg_advisory_xact_lock(hashtext('uaa-audit-chain'))")
        for row in rows:
            existing = target.execute("SELECT event_type, actor_id, workspace_id, resource_id, details_json, occurred_at FROM audit_events WHERE event_id=?",
                                      (row["event_id"],)).fetchone()
            if existing:
                expected = tuple(existing[key] for key in ("event_type", "actor_id", "workspace_id",
                                                           "resource_id", "details_json", "occurred_at"))
                actual = tuple(row[key] for key in ("event_type", "actor_id", "workspace_id",
                                                    "resource_id", "details_json", "occurred_at"))
                if expected != actual:
                    raise RuntimeError(f"target audit event conflicts with source: {row['event_id']}")
                continue
            previous = target.execute("SELECT event_hash FROM audit_events ORDER BY sequence DESC LIMIT 1").fetchone()
            previous_hash = previous["event_hash"] if previous else GENESIS
            payload = {
                "event_id": row["event_id"], "occurred_at": row["occurred_at"],
                "event_type": row["event_type"], "actor_id": row["actor_id"],
                "workspace_id": row["workspace_id"], "resource_id": row["resource_id"],
                "details_json": row["details_json"], "previous_hash": previous_hash,
            }
            event_hash = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
            target.execute("""
                INSERT INTO audit_events(event_id, occurred_at, event_type, actor_id,
                    workspace_id, resource_id, details_json, previous_hash, event_hash)
                VALUES(?,?,?,?,?,?,?,?,?)
            """, (row["event_id"], row["occurred_at"], row["event_type"], row["actor_id"],
                  row["workspace_id"], row["resource_id"], row["details_json"], previous_hash, event_hash))
            target.execute("""
                INSERT INTO audit_event_migration_provenance(event_id, source_name, source_sequence, source_event_hash)
                VALUES(?,?,?,?) ON CONFLICT(event_id) DO NOTHING
            """, (row["event_id"], source_name[:128], row["sequence"], row["event_hash"]))
        target.commit()
    return len(rows)


def migrate(source_db: Path, source_root: Path, source_name: str, apply: bool) -> dict:
    if apply and not _postgres_url():
        raise RuntimeError("UAA_DATABASE_URL is required for --apply")
    if apply and psycopg is None:
        raise RuntimeError("psycopg is required for --apply")
    source = sqlite3.connect(f"file:{source_db.resolve()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    try:
        tables = _tables(source)
        audit_count = 0
        artifact_count = 0
        job_count = 0
        if apply:
            # Provision all target tables before moving any data.
            scratch = Path(tempfile.mkdtemp(prefix="uaa-migration-scratch-"))
            try:
                artifact_store = ArtifactStore(scratch, ":memory:")
                JobStore(":memory:")
                with artifact_store._connect() as target:
                    target.execute("""
                        CREATE TABLE IF NOT EXISTS audit_event_migration_provenance (
                            event_id TEXT PRIMARY KEY, source_name TEXT NOT NULL,
                            source_sequence BIGINT NOT NULL, source_event_hash TEXT NOT NULL
                        )
                    """)
                if "audit_events" in tables:
                    audit_count = _migrate_audit(source, source_name, True)
                artifact_count = _migrate_artifacts(source, artifact_store, source_root, True)
                job_count = _migrate_jobs(source, True)
                with artifact_store._connect() as target:
                    target.execute("""
                        CREATE TABLE IF NOT EXISTS artifact_retention_lock (
                            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                            owner_token TEXT, lease_until TEXT NOT NULL
                        )
                    """)
                    # Never carry a possibly stale SQLite lease into the new runtime.
                    from datetime import datetime, timezone
                    target.execute("""
                        INSERT INTO artifact_retention_lock(singleton, owner_token, lease_until)
                        VALUES(1, NULL, ?) ON CONFLICT(singleton) DO UPDATE
                        SET owner_token=NULL, lease_until=excluded.lease_until
                    """, (datetime.now(timezone.utc).isoformat(),))
            finally:
                import shutil
                shutil.rmtree(scratch, ignore_errors=True)
        else:
            if "audit_events" in tables:
                audit_count = _migrate_audit(source, source_name, False)
            artifact_count = len(source.execute("SELECT * FROM artifacts").fetchall()) if "artifacts" in tables else 0
            job_count = len(source.execute("SELECT * FROM jobs").fetchall()) if "jobs" in tables else 0
            if "artifacts" in tables:
                for row in source.execute("SELECT * FROM artifacts WHERE storage_key NOT LIKE 'deleted:%'"):
                    _verify_local_object(source_root, row)
        return {
            "mode": "apply" if apply else "dry-run",
            "source": source_name,
            "artifacts": artifact_count,
            "jobs": job_count,
            "audit_events_verified": audit_count,
            "source_preserved": True,
            "note": "SQLite source remains unchanged; verify target counts and hashes before switching runtime configuration.",
        }
    finally:
        source.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True,
                        help="private SQLite artifact object directory; required even when this DB has no artifacts")
    parser.add_argument("--source-name", default="legacy-sqlite", help="non-secret label for audit provenance")
    parser.add_argument("--apply", action="store_true", help="perform writes; without this flag only verify/dry-run")
    args = parser.parse_args()
    if not args.source_db.is_file():
        parser.error("--source-db must be an existing SQLite file")
    if not args.source_root.is_dir():
        parser.error("--source-root must be an existing private directory")
    try:
        result = migrate(args.source_db, args.source_root, args.source_name, args.apply)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:500]}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps({"ok": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
