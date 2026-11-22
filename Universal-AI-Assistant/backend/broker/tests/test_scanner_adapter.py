import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from artifact_store import ArtifactStore, InvalidScanAttestation
from scanner_adapter import ArtifactScannerAdapter, ScannerVerdict


def source_zip():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("src/main.py", "print('safe')")
    return data.getvalue()


class FakeScanner:
    def __init__(self, *, result="approved", wrong_digest=False, failure=None):
        self.result = result
        self.wrong_digest = wrong_digest
        self.failure = failure
        self.received = b""

    def scan(self, stream, *, expected_sha256, scan_job_id):
        self.received = stream.read()
        if self.failure:
            raise self.failure
        digest = hashlib.sha256(self.received).hexdigest()
        if self.wrong_digest:
            digest = "0" * 64
        return ScannerVerdict(self.result, digest, "test-scanner", "1.0")


class ArtifactScannerAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = ArtifactStore(root / "objects", root / "db.sqlite3")
        self.payload = source_zip()
        self.item = self.store.ingest(
            actor_id="owner", workspace_id="workspace", kind="source_archive",
            original_name="source.zip", stream=io.BytesIO(self.payload))

    def tearDown(self):
        self.temp.cleanup()

    def events(self):
        from audit_log import AuditLog
        return AuditLog(self.store.database).list_events(
            actor_id="owner", workspace_id="workspace")

    def test_scanner_verdict_attests_exact_quarantined_bytes(self):
        scanner = FakeScanner()
        result = ArtifactScannerAdapter(self.store, scanner).scan(
            artifact_id=self.item.artifact_id, scan_job_id="scan-job-1")
        self.assertEqual(result.artifact.status, "approved")
        self.assertEqual(scanner.received, self.payload)
        self.assertEqual(result.engine_id, "test-scanner")
        events = self.events()
        self.assertEqual([event["event_type"] for event in events],
                         ["artifact.ingested", "artifact.scan_started", "artifact.approved"])
        self.assertEqual(events[-1]["details"]["scanner_engine"], "test-scanner")
        self.assertEqual(events[-1]["details"]["scanner_version"], "1.0")

    def test_digest_mismatch_aborts_lease_and_keeps_artifact_quarantined(self):
        scanner = FakeScanner(wrong_digest=True)
        adapter = ArtifactScannerAdapter(self.store, scanner)
        with self.assertRaises(InvalidScanAttestation):
            adapter.scan(artifact_id=self.item.artifact_id, scan_job_id="scan-job-2")
        self.assertEqual(self.store.get_metadata(
            artifact_id=self.item.artifact_id, actor_id="owner",
            workspace_id="workspace").status, "quarantined")
        self.assertEqual([event["event_type"] for event in self.events()],
                         ["artifact.ingested", "artifact.scan_started", "artifact.scan_failed"])
        with self.store._connect() as db:
            self.assertIsNone(db.execute(
                "SELECT 1 FROM artifact_scans WHERE artifact_id=?",
                (self.item.artifact_id,)).fetchone())

    def test_scanner_exception_aborts_lease_for_safe_retry(self):
        scanner = FakeScanner(failure=RuntimeError("scanner unavailable"))
        adapter = ArtifactScannerAdapter(self.store, scanner)
        with self.assertRaisesRegex(RuntimeError, "scanner unavailable"):
            adapter.scan(artifact_id=self.item.artifact_id, scan_job_id="scan-job-3")
        next_result = ArtifactScannerAdapter(self.store, FakeScanner()).scan(
            artifact_id=self.item.artifact_id, scan_job_id="scan-job-4")
        self.assertEqual(next_result.artifact.status, "approved")

    def test_cleanup_failure_does_not_mask_original_scanner_error(self):
        from unittest.mock import patch
        scanner = FakeScanner(failure=RuntimeError("scanner unavailable"))
        adapter = ArtifactScannerAdapter(self.store, scanner)
        with patch.object(self.store, "abort_scan", side_effect=OSError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "scanner unavailable"):
                adapter.scan(artifact_id=self.item.artifact_id, scan_job_id="scan-job-cleanup")

    def test_rejected_verdict_never_approves_artifact(self):
        scanner = FakeScanner(result="rejected")
        result = ArtifactScannerAdapter(self.store, scanner).scan(
            artifact_id=self.item.artifact_id, scan_job_id="scan-job-5")
        self.assertEqual(result.artifact.status, "rejected")


    def test_scanner_open_rejects_bytes_changed_after_lease_creation(self):
        lease = self.store.begin_scan(
            artifact_id=self.item.artifact_id, scan_job_id="tamper-job")
        with self.store._connect() as db:
            row = db.execute("SELECT storage_key FROM artifacts WHERE artifact_id=?",
                             (self.item.artifact_id,)).fetchone()
        (self.store.root / row["storage_key"]).write_bytes(b"changed after quarantine")
        from artifact_store import ArtifactAccessDenied
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_scanner(
                artifact_id=self.item.artifact_id, scan_job_id="tamper-job",
                token=lease.token)

    def test_abort_scan_requires_matching_job_and_token(self):
        lease = self.store.begin_scan(
            artifact_id=self.item.artifact_id, scan_job_id="abort-job")
        self.assertFalse(self.store.abort_scan(
            artifact_id=self.item.artifact_id, scan_job_id="wrong-job",
            token=lease.token))
        self.assertFalse(self.store.abort_scan(
            artifact_id=self.item.artifact_id, scan_job_id="abort-job",
            token="x" * 32))
        self.assertTrue(self.store.abort_scan(
            artifact_id=self.item.artifact_id, scan_job_id="abort-job",
            token=lease.token))
        self.assertEqual(self.events()[-1]["event_type"], "artifact.scan_failed")

    def test_scanner_cannot_open_artifact_with_another_jobs_lease(self):
        lease = self.store.begin_scan(
            artifact_id=self.item.artifact_id, scan_job_id="expected-job")
        with self.assertRaises(InvalidScanAttestation):
            self.store.open_for_scanner(
                artifact_id=self.item.artifact_id, scan_job_id="other-job",
                token=lease.token)


if __name__ == "__main__":
    unittest.main()
