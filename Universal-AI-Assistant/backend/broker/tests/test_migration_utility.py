import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from migrate_sqlite_to_managed import GENESIS, _canonical, _verify_local_object, _verify_source_audit, migrate


class MigrationUtilityTests(unittest.TestCase):
    def test_dry_run_needs_no_managed_credentials_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source_db = root / "legacy.sqlite3"
            connection = sqlite3.connect(source_db)
            connection.execute("CREATE TABLE marker (value TEXT)")
            connection.execute("INSERT INTO marker VALUES('untouched')")
            connection.commit()
            connection.close()
            objects = root / "objects"
            objects.mkdir(mode=0o700)
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("UAA_DATABASE_URL", None)
                result = migrate(source_db, objects, "dry-run-test", False)
            self.assertEqual(result["mode"], "dry-run")
            self.assertTrue(result["source_preserved"])
            check = sqlite3.connect(source_db)
            self.assertEqual(check.execute("SELECT value FROM marker").fetchone()[0], "untouched")
            check.close()

    def test_source_audit_chain_is_verified(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("""CREATE TABLE audit_events (
            sequence INTEGER, event_id TEXT, occurred_at TEXT, event_type TEXT,
            actor_id TEXT, workspace_id TEXT, resource_id TEXT, details_json TEXT,
            previous_hash TEXT, event_hash TEXT
        )""")
        payload = {
            "event_id": str(uuid.uuid4()), "occurred_at": "2026-11-22T00:00:00+00:00",
            "event_type": "job.created", "actor_id": "owner", "workspace_id": "ws",
            "resource_id": "job-1", "details_json": json.dumps({"safe": True}, separators=(",", ":")),
            "previous_hash": GENESIS,
        }
        digest = hashlib.sha256(_canonical(payload).encode()).hexdigest()
        connection.execute(
            "INSERT INTO audit_events VALUES(1,?,?,?,?,?,?,?,?,?)",
            (payload["event_id"], payload["occurred_at"], payload["event_type"],
             payload["actor_id"], payload["workspace_id"], payload["resource_id"],
             payload["details_json"], payload["previous_hash"], digest))
        _verify_source_audit(connection.execute("SELECT * FROM audit_events ORDER BY sequence").fetchall())
        connection.execute("UPDATE audit_events SET details_json='{}'")
        with self.assertRaisesRegex(RuntimeError, "audit chain failed"):
            _verify_source_audit(connection.execute("SELECT * FROM audit_events ORDER BY sequence").fetchall())

    def test_local_artifact_copy_requires_exact_digest_and_regular_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact_id = str(uuid.uuid4())
            key = artifact_id + ".zip"
            payload = b"verified archive bytes"
            (root / key).write_bytes(payload)
            os.chmod(root / key, 0o600)
            db = sqlite3.connect(":memory:")
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE item (artifact_id TEXT, storage_key TEXT, size_bytes INTEGER, sha256 TEXT)")
            db.execute("INSERT INTO item VALUES(?,?,?,?)",
                       (artifact_id, key, len(payload), hashlib.sha256(payload).hexdigest()))
            row = db.execute("SELECT * FROM item").fetchone()
            _verify_local_object(root, row)
            db.execute("UPDATE item SET sha256=?", ("0" * 64,))
            with self.assertRaisesRegex(RuntimeError, "digest/size mismatch"):
                _verify_local_object(root, db.execute("SELECT * FROM item").fetchone())

    def test_migration_rejects_unsafe_object_keys(self):
        with tempfile.TemporaryDirectory() as temp:
            db = sqlite3.connect(":memory:")
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE item (artifact_id TEXT, storage_key TEXT, size_bytes INTEGER, sha256 TEXT)")
            db.execute("INSERT INTO item VALUES('id','../../outside.zip',0,'')")
            with self.assertRaisesRegex(RuntimeError, "unsafe artifact storage key"):
                _verify_local_object(Path(temp), db.execute("SELECT * FROM item").fetchone())


if __name__ == "__main__":
    unittest.main()
