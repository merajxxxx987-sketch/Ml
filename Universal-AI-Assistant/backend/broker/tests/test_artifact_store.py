import hashlib
import io
import tempfile
import unittest
import zipfile
import sqlite3
import stat
from pathlib import Path

from audit_log import AuditLog
from artifact_store import (
    ArtifactAccessDenied, ArtifactError, ArtifactNotFound, ArtifactStore,
    InvalidScanAttestation, ScanConflict,
)


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class ArtifactStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = ArtifactStore(root / "private" / "objects",
                                   root / "private" / "metadata.sqlite3",
                                   max_apk_bytes=4096, max_archive_bytes=4096)

    def tearDown(self):
        self.temp.cleanup()

    def ingest(self, kind="source_archive", name="source.zip", files=None):
        payload = make_zip(files or {"main.py": b"print(1)"})
        item = self.store.ingest(actor_id="owner", workspace_id="ws", kind=kind,
                                 original_name=name, stream=io.BytesIO(payload))
        return item, payload

    def approve(self, item, payload, job="scan-job-1"):
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id=job)
        return self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id=job,
                                      token=lease.token, scanned_sha256=hashlib.sha256(payload).hexdigest(),
                                      result="approved")

    def test_ingest_hashes_and_quarantines_apk(self):
        payload = make_zip({"AndroidManifest.xml": b"manifest", "classes.dex": b"dex"})
        item = self.store.ingest(actor_id="owner", workspace_id="ws", kind="apk",
                                 original_name="sample.apk", stream=io.BytesIO(payload))
        self.assertEqual(item.status, "quarantined")
        self.assertEqual(item.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(item.size_bytes, len(payload))
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")

    def test_only_attested_artifact_can_be_opened_by_worker(self):
        item, payload = self.ingest()
        approved = self.approve(item, payload)
        self.assertEqual(approved.status, "approved")
        with self.store.open_for_worker(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws") as source:
            self.assertEqual(source.read(), payload)

    def test_rejected_artifact_remains_unavailable(self):
        item, payload = self.ingest()
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="scan-reject")
        self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id="scan-reject",
                               token=lease.token, scanned_sha256=item.sha256, result="rejected")
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")

    def test_malformed_scanner_callback_is_rejected_without_crashing(self):
        item, _ = self.ingest()
        with self.assertRaises(ValueError):
            self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id="job",
                                   token=None, scanned_sha256=item.sha256, result="approved")
        with self.assertRaises(ValueError):
            self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id="job",
                                   token="x" * 20, scanned_sha256=item.sha256, result=[])
    def test_wrong_job_token_or_digest_cannot_approve(self):
        item, payload = self.ingest()
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="trusted-scan")
        args = dict(artifact_id=item.artifact_id, token=lease.token, scanned_sha256=item.sha256, result="approved")
        with self.assertRaises(InvalidScanAttestation):
            self.store.finish_scan(scan_job_id="forged-job", **args)
        with self.assertRaises(InvalidScanAttestation):
            self.store.finish_scan(scan_job_id="trusted-scan", **{**args, "scanned_sha256": "0" * 64})
        with self.assertRaises(InvalidScanAttestation):
            self.store.finish_scan(scan_job_id="trusted-scan", **{**args, "token": "wrong-token"})
        self.assertEqual(self.store.get_metadata(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws").status, "quarantined")

    def test_scan_lease_is_single_use_and_blocks_concurrent_scan(self):
        item, payload = self.ingest()
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="scan-one")
        with self.assertRaises(ScanConflict):
            self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="scan-two")
        self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id="scan-one",
                               token=lease.token, scanned_sha256=item.sha256, result="approved")
        with self.assertRaises(ScanConflict):
            self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="scan-three")

    def test_artifact_file_tampering_after_approval_is_detected(self):
        item, payload = self.ingest()
        self.approve(item, payload)
        path = Path(self.temp.name) / "private" / "objects" / (item.artifact_id + ".zip")
        path.write_bytes(payload + b"tampered")
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")

    def test_other_actor_or_workspace_cannot_read_metadata(self):
        item, _ = self.ingest()
        with self.assertRaises(ArtifactNotFound):
            self.store.get_metadata(artifact_id=item.artifact_id, actor_id="intruder", workspace_id="ws")
        with self.assertRaises(ArtifactNotFound):
            self.store.get_metadata(artifact_id=item.artifact_id, actor_id="owner", workspace_id="other-ws")

    def test_rejects_bad_extension_empty_and_non_zip(self):
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="apk",
                              original_name="file.zip", stream=io.BytesIO(b"PK\x03\x04"))
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="empty.zip", stream=io.BytesIO(b""))
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="fake.zip", stream=io.BytesIO(b"not a zip"))

    def test_rejects_oversized_stream_and_cleans_temporary_file(self):
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="big.zip", stream=io.BytesIO(b"PK\x03\x04" + b"x" * 5000))
        objects = list((Path(self.temp.name) / "private" / "objects").iterdir())
        self.assertEqual(objects, [])

    def test_rejects_archive_path_traversal_and_symlinks(self):
        for bad_name in ("../escape.txt", "/absolute.txt", "C:/drive.txt"):
            with self.subTest(name=bad_name), self.assertRaises(ValueError):
                self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                                  original_name="bad.zip", stream=io.BytesIO(make_zip({bad_name: b"x"})))

    def test_apk_requires_android_manifest(self):
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="apk",
                              original_name="not-app.apk", stream=io.BytesIO(make_zip({"readme.txt": b"not an apk"})))

    def test_filename_is_never_used_as_storage_path(self):
        item, _ = self.ingest(name="../../evil.zip")
        files = list((Path(self.temp.name) / "private" / "objects").iterdir())
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].name, item.artifact_id + ".zip")


    def test_expired_scan_lease_cannot_approve(self):
        item, _ = self.ingest()
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="expired-scan")
        with self.store._connect() as db:
            db.execute("UPDATE artifact_scans SET expires_at=? WHERE artifact_id=?",
                       ("2000-01-01T00:00:00+00:00", item.artifact_id))
        with self.assertRaises(InvalidScanAttestation):
            self.store.finish_scan(artifact_id=item.artifact_id, scan_job_id="expired-scan",
                                   token=lease.token, scanned_sha256=item.sha256, result="approved")

    def test_rejects_zip_symlink_entry(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            link = zipfile.ZipInfo("linked-file")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "target")
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="link.zip", stream=io.BytesIO(buffer.getvalue()))

    def test_rejects_zip_special_file_entry(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            fifo = zipfile.ZipInfo("named-pipe")
            fifo.create_system = 3
            fifo.external_attr = (stat.S_IFIFO | 0o600) << 16
            archive.writestr(fifo, "not a regular file")
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="special.zip", stream=io.BytesIO(buffer.getvalue()))

    def test_expired_approved_artifact_is_denied_before_scheduler_runs(self):
        item, payload = self.ingest()
        self.approve(item, payload)
        with self.store._connect() as db:
            db.execute("UPDATE artifacts SET expires_at=? WHERE artifact_id=?",
                       ("2000-01-01T00:00:00+00:00", item.artifact_id))
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(
                artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")

    def test_expired_quarantined_artifact_cannot_start_a_scan(self):
        item, _ = self.ingest()
        with self.store._connect() as db:
            db.execute("UPDATE artifacts SET expires_at=? WHERE artifact_id=?",
                       ("2000-01-01T00:00:00+00:00", item.artifact_id))
        with self.assertRaises(ScanConflict):
            self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="too-late")

    def test_rejects_extreme_compression_ratio(self):
        strict = ArtifactStore(Path(self.temp.name) / "strict" / "objects",
                               Path(self.temp.name) / "strict" / "db.sqlite3",
                               max_compression_ratio=5)
        payload = make_zip({"large.txt": b"A" * 12000})
        with self.assertRaises(ValueError):
            strict.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                          original_name="bomb.zip", stream=io.BytesIO(payload))


    def test_owner_deletion_revokes_access_and_keeps_tombstone(self):
        item, payload = self.ingest()
        self.approve(item, payload)
        self.assertTrue(self.store.delete_owned(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"))
        self.assertFalse(self.store.delete_owned(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"))
        self.assertEqual(self.store.get_metadata(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws").status, "deleted")
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(
                artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")
        self.assertEqual(list((Path(self.temp.name) / "private" / "objects").glob("*.zip")), [])

    def test_owner_cannot_delete_another_workspace_artifact(self):
        item, _ = self.ingest()
        with self.assertRaises(ArtifactNotFound):
            self.store.delete_owned(
                artifact_id=item.artifact_id, actor_id="other", workspace_id="ws")

    def test_expired_artifacts_are_purged_in_bounded_batches(self):
        from datetime import datetime, timedelta, timezone
        item, _ = self.ingest()
        deleted = self.store.purge_expired(
            now=datetime.now(timezone.utc) + timedelta(days=31), limit=1)
        self.assertEqual(deleted, [item.artifact_id])
        self.assertEqual(self.store.get_metadata(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws").status, "deleted")
        self.assertEqual(list((Path(self.temp.name) / "private" / "objects").glob("*.zip")), [])

    def test_retention_policy_must_be_positive(self):
        with self.assertRaises(ValueError):
            ArtifactStore(Path(self.temp.name) / "other", ":memory:", retention_days=0)

    def test_artifact_lifecycle_audit_is_atomic_and_hash_chained(self):
        item, payload = self.ingest()
        lease = self.store.begin_scan(artifact_id=item.artifact_id, scan_job_id="audit-scan")
        self.store.finish_scan(
            artifact_id=item.artifact_id, scan_job_id="audit-scan", token=lease.token,
            scanned_sha256=hashlib.sha256(payload).hexdigest(), result="approved")
        audit = AuditLog(self.store.database)
        events = audit.list_events(actor_id="owner", workspace_id="ws")
        self.assertEqual(
            [event["event_type"] for event in events],
            ["artifact.ingested", "artifact.scan_started", "artifact.approved"],
        )
        self.assertTrue(audit.verify_chain())

    def test_owner_deletion_is_audited_in_same_database(self):
        item, _ = self.ingest()
        self.store.delete_owned(artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws")
        audit = AuditLog(self.store.database)
        events = audit.list_events(actor_id="owner", workspace_id="ws")
        self.assertEqual(events[-1]["event_type"], "artifact.deleted")
        self.assertEqual(events[-1]["resource_id"], item.artifact_id)



    def test_completed_tombstone_is_not_reprocessed_and_repeat_delete_is_safe(self):
        item, _ = self.ingest()
        self.assertTrue(self.store.delete_owned(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"))
        self.assertFalse(self.store.delete_owned(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"))
        self.assertEqual(self.store.purge_expired(limit=1), [])
        with self.store._connect() as db:
            row = db.execute("SELECT storage_key FROM artifacts WHERE artifact_id=?",
                             (item.artifact_id,)).fetchone()
        self.assertEqual(row["storage_key"], "deleted:" + item.artifact_id)

    def test_existing_database_gets_retention_deadlines_on_upgrade(self):
        legacy_db = Path(self.temp.name) / "legacy.sqlite3"
        with sqlite3.connect(legacy_db) as db:
            db.execute("""
                CREATE TABLE artifacts (
                    artifact_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL, kind TEXT NOT NULL,
                    original_name TEXT NOT NULL, storage_key TEXT NOT NULL UNIQUE,
                    size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL
                )
            """)
            db.execute("""
                INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?)
            """, ("legacy-id", "owner", "ws", "source_archive", "old.zip",
                  "legacy-id.zip", 1, "a" * 64, "quarantined", "2026-01-01T00:00:00+00:00"))
        upgraded = ArtifactStore(Path(self.temp.name) / "legacy-objects", legacy_db,
                                 retention_days=10)
        item = upgraded.get_metadata(
            artifact_id="legacy-id", actor_id="owner", workspace_id="ws")
        self.assertEqual(item.expires_at, "2026-01-11T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
