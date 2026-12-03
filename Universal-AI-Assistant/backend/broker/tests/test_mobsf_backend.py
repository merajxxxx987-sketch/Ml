import hashlib
import io
import json
import unittest
import tempfile
import zipfile
from pathlib import Path

from mobsf_backend import MobSFScannerBackend
from mobsf_client import MobSFClient
from artifact_store import ArtifactStore
from scanner_adapter import ArtifactScannerAdapter


class FakeTransport:
    def __call__(self, method, path, headers, body, content_length, timeout):
        payload = body.read()
        if path == "/api/v1/upload":
            marker = b'filename="'
            file_name = payload.split(marker, 1)[1].split(b'"', 1)[0]
            return 200, json.dumps({
                "hash": "b" * 32, "file_name": file_name.decode(),
                "scan_type": "apk"
            }).encode()
        if path == "/api/v1/scan":
            return 200, b'{"status":"completed"}'
        if path == "/api/v1/report_json":
            return 200, b'{"security_score":88}'
        raise AssertionError(path)


class MobSFBackendTests(unittest.TestCase):
    def test_explicit_policy_creates_attested_scanner_verdict(self):
        client = MobSFClient(
            "https://mobsf.internal", "secret",
            allowed_hosts={"mobsf.internal"}, request=FakeTransport()
        )
        backend = MobSFScannerBackend(
            client, engine_version="test-build",
            verdict_policy=lambda report: (
                "approved" if report["security_score"] >= 80 else "rejected"
            ),
        )
        payload = b"APK bytes for test"
        verdict = backend.scan(
            io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
            scan_job_id="job-1",
        )
        self.assertEqual(verdict.result, "approved")
        self.assertEqual(verdict.scanned_sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(verdict.engine_id, "mobsf")
        self.assertEqual(verdict.engine_version, "test-build")

    def test_backend_requires_explicit_verdict_policy(self):
        client = MobSFClient(
            "https://mobsf.internal", "secret",
            allowed_hosts={"mobsf.internal"}, request=FakeTransport()
        )
        with self.assertRaises(ValueError):
            MobSFScannerBackend(client, engine_version="test", verdict_policy=None)


    def test_real_artifact_store_to_mobsf_fake_transport_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apk_path = root / "fixture.apk"
            with zipfile.ZipFile(apk_path, "w") as apk:
                apk.writestr("AndroidManifest.xml", b"fixture manifest")
                apk.writestr("classes.dex", b"fixture dex")
            payload = apk_path.read_bytes()
            store = ArtifactStore(root / "objects", root / "artifacts.sqlite3")
            artifact = store.ingest(
                actor_id="owner", workspace_id="workspace", kind="apk",
                original_name="fixture.apk", stream=io.BytesIO(payload),
            )
            client = MobSFClient(
                "https://mobsf.internal", "server-secret",
                allowed_hosts={"mobsf.internal"}, request=FakeTransport(),
            )
            backend = MobSFScannerBackend(
                client, engine_version="mobsf-test-build",
                verdict_policy=lambda report: (
                    "approved" if report["security_score"] >= 80 else "rejected"
                ),
            )
            execution = ArtifactScannerAdapter(store, backend).scan(
                artifact_id=artifact.artifact_id, scan_job_id="mobsf-e2e-job"
            )
            self.assertEqual(execution.artifact.status, "approved")
            self.assertEqual(execution.engine_id, "mobsf")
            self.assertEqual(execution.artifact.sha256, hashlib.sha256(payload).hexdigest())



if __name__ == "__main__":
    unittest.main()
