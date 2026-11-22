from __future__ import annotations

"""One-time, read-only-source migration for the three Agent Gateway SQLite stores.

Dry-run is the default. Use --apply only during a maintenance window after
backing up all source files and confirming the PostgreSQL target is the right DB.
No source database is modified or deleted. Ephemeral device challenges are
intentionally excluded. Any in-flight GitHub proposal approval blocks migration.
"""

import argparse
import os
import sqlite3
import stat
import sys
from pathlib import Path

SOURCES = (
    ("sessions", "UAA_SESSION_DB_PATH", "/data/uaa-sessions.sqlite3"),
    ("devices", "UAA_DEVICE_LOCK_DB_PATH", "/data/uaa-device-lock.sqlite3"),
    ("proposals", "UAA_GITHUB_PROPOSALS_DB_PATH", "/data/uaa-github-proposals.sqlite3"),
)

TABLES = {
    "sessions": {
        "owner_sessions": ("token_id", "issued_at", "expires_at", "revoked_at"),
        "unlock_attempts": ("client_key", "attempted_at"),
    },
    "devices": {
        "device_lock_devices": (
            "device_id", "public_key_der", "created_at", "last_used_at", "revoked_at"
        ),
        "device_lock_attempts": ("client_key", "window_started", "attempts"),
    },
    "proposals": {
        "github_change_proposals": (
            "proposal_id", "path", "content", "content_sha256", "message",
            "base_sha", "status", "created_at", "expires_at", "decided_at", "commit_sha"
        ),
    },
}

DDL = (
    """CREATE TABLE IF NOT EXISTS uaa_owner_sessions (
        token_id TEXT PRIMARY KEY, issued_at BIGINT NOT NULL,
        expires_at BIGINT NOT NULL, revoked_at BIGINT)""",
    """CREATE INDEX IF NOT EXISTS uaa_owner_sessions_expiry
        ON uaa_owner_sessions(expires_at)""",
    """CREATE TABLE IF NOT EXISTS uaa_unlock_attempts (
        client_key TEXT NOT NULL, attempted_at BIGINT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS uaa_unlock_attempts_client_time
        ON uaa_unlock_attempts(client_key, attempted_at)""",
    """CREATE TABLE IF NOT EXISTS device_lock_devices (
        device_id TEXT PRIMARY KEY, public_key_der BYTEA NOT NULL,
        created_at BIGINT NOT NULL, last_used_at BIGINT, revoked_at BIGINT)""",
    """CREATE TABLE IF NOT EXISTS device_lock_attempts (
        client_key TEXT PRIMARY KEY, window_started BIGINT NOT NULL,
        attempts INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS github_change_proposals (
        proposal_id TEXT PRIMARY KEY, path TEXT NOT NULL, content TEXT NOT NULL,
        content_sha256 TEXT NOT NULL, message TEXT NOT NULL, base_sha TEXT,
        status TEXT NOT NULL CHECK(status IN
        ('pending','approving','approved','rejected','expired','conflict','failed')),
        created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        decided_at TEXT, commit_sha TEXT)""",
    """CREATE INDEX IF NOT EXISTS uaa_github_proposals_created
        ON github_change_proposals(created_at)""",
    """CREATE INDEX IF NOT EXISTS uaa_github_proposals_expiry
        ON github_change_proposals(status, expires_at)""",
)

TARGETS = {
    ("sessions", "owner_sessions"): "uaa_owner_sessions",
    ("sessions", "unlock_attempts"): "uaa_unlock_attempts",
    ("devices", "device_lock_devices"): "device_lock_devices",
    ("devices", "device_lock_attempts"): "device_lock_attempts",
    ("proposals", "github_change_proposals"): "github_change_proposals",
}


class MigrationError(RuntimeError):
    pass


def _source_path(env_name: str, default: str) -> Path:
    raw = os.getenv(env_name, default)
    path = Path(raw)
    if not path.is_absolute():
        raise MigrationError(f"{env_name} must be an absolute SQLite path.")
    if path.is_symlink():
        raise MigrationError(f"{env_name} must not point to a symbolic link.")
    return path


def _read_source(path: Path, kind: str) -> dict[str, list[tuple]]:
    if not path.exists():
        return {}
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise MigrationError(f"Source for {kind} is not a regular file.")
    uri = path.resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        check = db.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise MigrationError(f"SQLite integrity check failed for {kind}.")
        existing = {
            row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        result: dict[str, list[tuple]] = {}
        for table, columns in TABLES[kind].items():
            if table not in existing:
                continue
            selected = ",".join('"' + col + '"' for col in columns)
            rows = db.execute(f'SELECT {selected} FROM "{table}"').fetchall()
            result[table] = [tuple(row[col] for col in columns) for row in rows]
        if kind == "proposals":
            for row in result.get("github_change_proposals", []):
                if row[6] == "approving":
                    raise MigrationError(
                        "A GitHub proposal is in 'approving' state. Reconcile it "
                        "against GitHub before migration; do not copy an ambiguous commit."
                    )
        return result
    finally:
        db.close()


def _target_tables(connection) -> None:
    for statement in DDL:
        connection.execute(statement)


def _check_conflicts(connection, staged: dict) -> None:
    for (kind, source_table), target_table in TARGETS.items():
        rows = staged.get((kind, source_table), [])
        if not rows:
            continue
        columns = TABLES[kind][source_table]
        key = columns[0]
        selected = ",".join('"' + col + '"' for col in columns)
        for row in rows:
            existing = connection.execute(
                f'SELECT {selected} FROM "{target_table}" WHERE "{key}"=%s',
                (row[0],),
            ).fetchone()
            if existing is not None and tuple(existing) != tuple(row):
                raise MigrationError(
                    f"Target conflict in {target_table}; no rows were written."
                )


def _apply(connection, staged: dict) -> int:
    _target_tables(connection)
    _check_conflicts(connection, staged)
    total = 0
    for (kind, source_table), target_table in TARGETS.items():
        rows = staged.get((kind, source_table), [])
        if not rows:
            continue
        columns = TABLES[kind][source_table]
        names = ",".join('"' + col + '"' for col in columns)
        placeholders = ",".join(["%s"] * len(columns))
        key = columns[0]
        for row in rows:
            connection.execute(
                f'INSERT INTO "{target_table}" ({names}) VALUES ({placeholders}) '
                f'ON CONFLICT ("{key}") DO NOTHING',
                row,
            )
            total += 1
    return total


def migrate(*, apply: bool) -> dict:
    staged: dict[tuple[str, str], list[tuple]] = {}
    counts: dict[str, dict[str, int]] = {}
    for kind, env_name, default in SOURCES:
        path = _source_path(env_name, default)
        source = _read_source(path, kind)
        counts[kind] = {table: len(rows) for table, rows in source.items()}
        for table, rows in source.items():
            staged[(kind, table)] = rows

    if not apply:
        return {"mode": "dry-run", "counts": counts, "rows": sum(
            len(rows) for rows in staged.values()
        )}

    dsn = os.getenv("UAA_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise MigrationError("UAA_DATABASE_URL must be a PostgreSQL URL for --apply.")
    try:
        import psycopg
    except ImportError as error:
        raise MigrationError("Install gateway requirements before --apply.") from error

    with psycopg.connect(dsn, connect_timeout=5) as connection:
        total = _apply(connection, staged)
    return {"mode": "apply", "counts": counts, "rows": total}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true",
        help="write to UAA_DATABASE_URL; default is a read-only dry-run",
    )
    args = parser.parse_args()
    try:
        result = migrate(apply=args.apply)
    except MigrationError as error:
        print(f"Migration blocked: {error}", file=sys.stderr)
        return 2
    print(f"Mode: {result['mode']}")
    for source, tables in result["counts"].items():
        print(f"{source}: " + ", ".join(
            f"{table}={count}" for table, count in sorted(tables.items())
        ))
    print(f"Rows inspected: {result['rows']}")
    if not args.apply:
        print("No target writes performed. Re-run with --apply only during cutover.")
    else:
        print("Migration committed. SQLite sources remain unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
