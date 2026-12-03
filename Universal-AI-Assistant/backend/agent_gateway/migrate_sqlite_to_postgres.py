from __future__ import annotations

"""One-time, read-only-source migration for Agent Gateway SQLite stores.

Dry-run is the default. Use --apply only during a maintenance window after
backing up sources and confirming the PostgreSQL target. SQLite sources are
never modified or deleted. Ephemeral device challenges are intentionally
excluded. An in-flight GitHub approval blocks migration pending reconciliation.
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
        "device_lock_devices": ("device_id", "public_key_der", "created_at", "last_used_at", "revoked_at"),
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
    "CREATE INDEX IF NOT EXISTS uaa_owner_sessions_expiry ON uaa_owner_sessions(expires_at)",
    """CREATE TABLE IF NOT EXISTS uaa_unlock_attempts (
        client_key TEXT NOT NULL, attempted_at BIGINT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS uaa_unlock_attempts_client_time ON uaa_unlock_attempts(client_key, attempted_at)",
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
    "CREATE INDEX IF NOT EXISTS uaa_github_proposals_created ON github_change_proposals(created_at)",
    "CREATE INDEX IF NOT EXISTS uaa_github_proposals_expiry ON github_change_proposals(status, expires_at)",
    """CREATE TABLE IF NOT EXISTS uaa_sqlite_migration_rows (
        source_name TEXT NOT NULL, source_row_id BIGINT NOT NULL,
        PRIMARY KEY(source_name, source_row_id))""",
)

TARGETS = {
    ("sessions", "owner_sessions"): "uaa_owner_sessions",
    ("devices", "device_lock_devices"): "device_lock_devices",
    ("devices", "device_lock_attempts"): "device_lock_attempts",
    ("proposals", "github_change_proposals"): "github_change_proposals",
}


class MigrationError(RuntimeError):
    pass


def _source_path(env_name: str, default: str) -> Path:
    path = Path(os.getenv(env_name, default))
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
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MigrationError(f"SQLite integrity check failed for {kind}.")
        existing = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        result: dict[str, list[tuple]] = {}
        for table, columns in TABLES[kind].items():
            if table not in existing:
                continue
            selected = ",".join('"' + col + '"' for col in columns)
            if kind == "sessions" and table == "unlock_attempts":
                # rowid gives each repeated attempt a stable id for idempotent import.
                rows = db.execute(
                    f'SELECT rowid AS __source_row_id, {selected} FROM "{table}" ORDER BY rowid'
                ).fetchall()
                result[table] = [
                    (row["__source_row_id"], *(row[col] for col in columns)) for row in rows
                ]
            else:
                rows = db.execute(f'SELECT {selected} FROM "{table}"').fetchall()
                result[table] = [tuple(row[col] for col in columns) for row in rows]
        if kind == "proposals":
            if any(row[6] == "approving" for row in result.get("github_change_proposals", [])):
                raise MigrationError(
                    "A GitHub proposal is in 'approving' state. Reconcile it against "
                    "GitHub before migration; do not copy an ambiguous commit."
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
                f'SELECT {selected} FROM "{target_table}" WHERE "{key}"=%s', (row[0],)
            ).fetchone()
            if existing is not None and tuple(existing) != tuple(row):
                raise MigrationError(f"Target conflict in {target_table}; no rows were written.")


def _apply(connection, staged: dict) -> int:
    _target_tables(connection)
    _check_conflicts(connection, staged)
    total = 0

    # unlock_attempts has no unique key by design; preserve repeated attempts.
    # The migration ledger makes re-runs idempotent using source SQLite rowid.
    for row in staged.get(("sessions", "unlock_attempts"), []):
        source_row_id, client_key, attempted_at = row
        inserted = connection.execute(
            """INSERT INTO uaa_sqlite_migration_rows(source_name, source_row_id)
               VALUES(%s, %s) ON CONFLICT DO NOTHING RETURNING source_row_id""",
            ("sessions:unlock_attempts", source_row_id),
        ).fetchone()
        if inserted is not None:
            connection.execute(
                "INSERT INTO uaa_unlock_attempts(client_key, attempted_at) VALUES(%s, %s)",
                (client_key, attempted_at),
            )
            total += 1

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
                f'ON CONFLICT ("{key}") DO NOTHING', row,
            )
            total += 1
    return total


def migrate(*, apply: bool) -> dict:
    staged: dict[tuple[str, str], list[tuple]] = {}
    counts: dict[str, dict[str, int]] = {}
    for kind, env_name, default in SOURCES:
        source = _read_source(_source_path(env_name, default), kind)
        counts[kind] = {table: len(rows) for table, rows in source.items()}
        for table, rows in source.items():
            staged[(kind, table)] = rows

    inspected = sum(len(rows) for rows in staged.values())
    if not apply:
        return {"mode": "dry-run", "counts": counts, "rows": inspected}

    dsn = os.getenv("UAA_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise MigrationError("UAA_DATABASE_URL must be a PostgreSQL URL for --apply.")
    try:
        import psycopg
    except ImportError as error:
        raise MigrationError("Install gateway requirements before --apply.") from error

    with psycopg.connect(dsn, connect_timeout=5) as connection:
        total = _apply(connection, staged)
    return {"mode": "apply", "counts": counts, "rows": inspected, "inserted": total}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="write to UAA_DATABASE_URL; default is a read-only dry-run")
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
    if args.apply:
        print(f"Rows inserted: {result['inserted']}. SQLite sources remain unchanged.")
    else:
        print("No target writes performed. Apply only during a controlled cutover.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
