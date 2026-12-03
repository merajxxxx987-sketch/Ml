from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import migrate_sqlite_to_postgres as migration


class GatewayMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.sessions = self.root / "sessions.sqlite3"
        self.devices = self.root / "devices.sqlite3"
        self.proposals = self.root / "proposals.sqlite3"
        isolated_env = {
            "UAA_SESSION_DB_PATH": str(self.sessions),
            "UAA_DEVICE_LOCK_DB_PATH": str(self.devices),
            "UAA_GITHUB_PROPOSALS_DB_PATH": str(self.proposals),
        }
        # Keep the disposable CI PostgreSQL DSN available to the integration test
        # while isolating all unrelated credentials and environment settings.
        if os.getenv("UAA_TEST_POSTGRES_URL"):
            isolated_env["UAA_TEST_POSTGRES_URL"] = os.environ["UAA_TEST_POSTGRES_URL"]
        self.env = patch.dict(os.environ, isolated_env, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_dry_run_is_read_only_and_needs_no_managed_credentials(self):
        db = sqlite3.connect(self.sessions)
        db.execute("""CREATE TABLE owner_sessions (
            token_id TEXT PRIMARY KEY, issued_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL, revoked_at INTEGER)""")
        db.execute("INSERT INTO owner_sessions VALUES(?,?,?,?)",
                   ("opaque-session-id", 100, 200, 150))
        db.execute("""CREATE TABLE unlock_attempts (
            client_key TEXT NOT NULL, attempted_at INTEGER NOT NULL)""")
        db.executemany("INSERT INTO unlock_attempts VALUES(?,?)", [("client-hash", 175), ("client-hash", 175)])
        db.commit()
        db.close()

        result = migration.migrate(apply=False)
        self.assertEqual(result["mode"], "dry-run")
        self.assertEqual(result["counts"]["sessions"]["owner_sessions"], 1)
        self.assertEqual(result["counts"]["sessions"]["unlock_attempts"], 2)
        self.assertFalse(os.getenv("UAA_DATABASE_URL"))

        check = sqlite3.connect(self.sessions)
        self.assertEqual(check.execute("SELECT revoked_at FROM owner_sessions").fetchone()[0], 150)
        self.assertEqual(check.execute("SELECT COUNT(*) FROM unlock_attempts").fetchone()[0], 2)
        check.close()

    def test_device_challenges_are_not_included_in_migration(self):
        db = sqlite3.connect(self.devices)
        db.executescript("""
            CREATE TABLE device_lock_devices (
                device_id TEXT PRIMARY KEY, public_key_der BLOB NOT NULL,
                created_at INTEGER NOT NULL, last_used_at INTEGER, revoked_at INTEGER);
            CREATE TABLE device_lock_attempts (
                client_key TEXT PRIMARY KEY, window_started INTEGER NOT NULL,
                attempts INTEGER NOT NULL);
            CREATE TABLE device_lock_challenges (
                challenge_id TEXT PRIMARY KEY, device_id TEXT NOT NULL,
                purpose TEXT NOT NULL, challenge BLOB NOT NULL,
                created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                public_key_der BLOB);
        """)
        db.execute("INSERT INTO device_lock_challenges VALUES(?,?,?,?,?,?,?)",
                   ("challenge", "d" * 32, "authenticate", b"nonce", 1, 2, None))
        db.commit()
        db.close()

        result = migration.migrate(apply=False)
        self.assertNotIn("device_lock_challenges", result["counts"]["devices"])

    def test_inflight_github_approval_blocks_migration(self):
        db = sqlite3.connect(self.proposals)
        db.execute("""CREATE TABLE github_change_proposals (
            proposal_id TEXT PRIMARY KEY, path TEXT NOT NULL, content TEXT NOT NULL,
            content_sha256 TEXT NOT NULL, message TEXT NOT NULL, base_sha TEXT,
            status TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
            decided_at TEXT, commit_sha TEXT)""")
        db.execute("INSERT INTO github_change_proposals VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   ("p" * 32, "file.py", "safe", "digest", "msg", None,
                    "approving", "now", "later", None, None))
        db.commit()
        db.close()

        with self.assertRaisesRegex(migration.MigrationError, "approving"):
            migration.migrate(apply=False)

    @unittest.skipUnless(os.getenv("UAA_TEST_POSTGRES_URL"), "disposable PostgreSQL CI service is not configured")
    def test_postgres_apply_preserves_duplicate_attempts_and_is_idempotent(self):
        import psycopg

        db = sqlite3.connect(self.sessions)
        db.execute("""CREATE TABLE unlock_attempts (
            client_key TEXT NOT NULL, attempted_at INTEGER NOT NULL)""")
        db.executemany("INSERT INTO unlock_attempts VALUES(?,?)", [
            ("client-hash", 175), ("client-hash", 175)
        ])
        db.commit()
        db.close()

        dsn = os.environ["UAA_TEST_POSTGRES_URL"]
        with psycopg.connect(dsn) as target:
            target.execute("DROP TABLE IF EXISTS uaa_sqlite_migration_rows")
            target.execute("DROP TABLE IF EXISTS uaa_unlock_attempts")
            target.execute("DROP TABLE IF EXISTS uaa_owner_sessions")
            target.execute("DROP TABLE IF EXISTS device_lock_devices")
            target.execute("DROP TABLE IF EXISTS device_lock_attempts")
            target.execute("DROP TABLE IF EXISTS github_change_proposals")

        with patch.dict(os.environ, {"UAA_DATABASE_URL": dsn}):
            first = migration.migrate(apply=True)
            second = migration.migrate(apply=True)

        self.assertEqual(first["inserted"], 2)
        self.assertEqual(second["inserted"], 0)
        with psycopg.connect(dsn) as target:
            count = target.execute("SELECT COUNT(*) FROM uaa_unlock_attempts").fetchone()[0]
            ledger = target.execute("SELECT COUNT(*) FROM uaa_sqlite_migration_rows").fetchone()[0]
            target.execute("DROP TABLE uaa_sqlite_migration_rows")
            target.execute("DROP TABLE uaa_unlock_attempts")
            target.execute("DROP TABLE uaa_owner_sessions")
            target.execute("DROP TABLE device_lock_devices")
            target.execute("DROP TABLE device_lock_attempts")
            target.execute("DROP TABLE github_change_proposals")
        self.assertEqual(count, 2)
        self.assertEqual(ledger, 2)


if __name__ == "__main__":
    unittest.main()
