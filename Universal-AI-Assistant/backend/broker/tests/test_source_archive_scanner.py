import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from source_archive_scanner import (
    SourceArchiveScannerBackend,
    SourceArchiveScanError,
    SourceScannerConfigurationError,
    load_source_verdict_policy,
)


def make_zip(entries=None):
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in (entries or [("src/main.py", b"print('safe')")]):
            archive.writestr(name, data)
    return payload.getvalue()


class SourceArchiveScannerTests(unittest.TestCase):
    def make_backend(self, root, decision="approved"):
        calls = []

        def policy(report):
            self.policy_report = report
            return decision

        backend = SourceArchiveScannerBackend(
            workspace_root=root,
            worker_url="https://worker.internal",
            worker_token="t" * 40,
            verdict_policy=policy,
        )

        def worker(job_id, operation, input_path):
            calls.append((job_id, operation, input_path))
            return {
                "job_id": job_id,
                "operation": operation,
                "status": "completed",
                "tool": operation.split(".")[-1], "tool_version": "1.0.0",
                "scanned_file_count": 1,
                "scanned_bytes": 12,
                "summary": {"finding_count": 0, "findings": []},
            }

        backend._call_worker = worker
        return backend, calls

    def test_all_three_private_scanners_and_explicit_policy_verdict(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            verdict = backend.scan(
                io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                scan_job_id="owner-scan-test",
            )
            self.assertEqual(verdict.result, "approved")
            self.assertEqual(verdict.scanned_sha256, hashlib.sha256(payload).hexdigest())
            self.assertEqual(
                [item[1] for item in calls],
                ["source.semgrep", "secrets.gitleaks", "filesystem.trivy"],
            )
            self.assertEqual(len({item[0] for item in calls}), 1)
            self.assertTrue(all(item[2] == "source" for item in calls))
            self.assertEqual(self.policy_report["schemaVersion"], 1)
            self.assertEqual(self.policy_report["scanners"]["source.semgrep"]["toolVersion"], "1.0.0")
            self.assertIn("1.0.0", verdict.engine_version)
            self.assertEqual(self.policy_report["scanners"]["secrets.gitleaks"]["summary"]["finding_count"], 0)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_extracted_source_tree_is_readable_by_private_worker_group(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, _ = self.make_backend(Path(temp))
            observed = []

            def inspect_staged_tree(job_id, operation, input_path):
                root = Path(temp) / job_id
                source = root / input_path
                staged_file = source / "src" / "main.py"
                observed.append((
                    root.stat().st_mode & 0o2770,
                    source.stat().st_mode & 0o2770,
                    (source / "src").stat().st_mode & 0o2770,
                    staged_file.stat().st_mode & 0o640,
                ))
                return {
                    "job_id": job_id, "operation": operation, "status": "completed",
                    "tool": operation.split(".")[-1], "tool_version": "1.0.0",
                    "scanned_file_count": 1, "scanned_bytes": 12,
                    "summary": {"finding_count": 0, "findings": []},
                }

            backend._call_worker = inspect_staged_tree
            verdict = backend.scan(
                io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                scan_job_id="owner-scan-shared-permissions",
            )
            self.assertEqual(verdict.result, "approved")
            self.assertEqual(len(observed), 3)
            for root_mode, source_mode, nested_mode, file_mode in observed:
                self.assertEqual(root_mode, 0o2770)
                self.assertEqual(source_mode, 0o2770)
                self.assertEqual(nested_mode, 0o2770)
                self.assertEqual(file_mode, 0o640)

    def test_policy_rejection_is_preserved(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, _ = self.make_backend(Path(temp), decision="rejected")
            verdict = backend.scan(
                io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                scan_job_id="owner-scan-reject",
            )
            self.assertEqual(verdict.result, "rejected")

    def test_invalid_policy_decision_fails_closed(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, _ = self.make_backend(Path(temp), decision="maybe")
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                    scan_job_id="owner-scan-invalid",
                )
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_digest_mismatch_fails_closed(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(payload), expected_sha256="0" * 64,
                    scan_job_id="owner-scan-digest",
                )
            self.assertEqual(calls, [])
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_path_traversal_is_rejected(self):
        payload = make_zip([("../outside.txt", b"bad")])
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                    scan_job_id="owner-scan-traversal",
                )
            self.assertFalse((Path(temp).parent / "outside.txt").exists())
            self.assertEqual(calls, [])

    def test_symlink_archive_member_is_rejected(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            info = zipfile.ZipInfo("src/link")
            info.create_system = 3
            info.external_attr = (0o120777 << 16)
            archive.writestr(info, "target")
        raw = payload.getvalue()
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(raw), expected_sha256=hashlib.sha256(raw).hexdigest(),
                    scan_job_id="owner-scan-symlink",
                )
            self.assertEqual(calls, [])

    def test_missing_or_invalid_trusted_policy_fails_closed(self):
        for setting in ("", "not-a-module", "module:bad-name", "missing.module:function"):
            with self.subTest(setting=setting), self.assertRaises(SourceScannerConfigurationError):
                load_source_verdict_policy(setting)

    def test_duplicate_archive_member_paths_are_rejected(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("src/main.py", "first")
            archive.writestr("src/main.py", "second")
        raw = payload.getvalue()
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(raw), expected_sha256=hashlib.sha256(raw).hexdigest(),
                    scan_job_id="owner-scan-duplicate",
                )
            self.assertEqual(calls, [])

    def test_empty_archive_path_components_are_rejected(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("src//main.py", "unsafe-normalized-path")
        raw = payload.getvalue()
        with tempfile.TemporaryDirectory() as temp:
            backend, calls = self.make_backend(Path(temp))
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(raw), expected_sha256=hashlib.sha256(raw).hexdigest(),
                    scan_job_id="owner-scan-empty-component",
                )
            self.assertEqual(calls, [])

    def test_oversized_combined_scanner_version_attestation_fails_closed(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, _ = self.make_backend(Path(temp))
            def oversized_worker(job_id, operation, input_path):
                return {
                    "job_id": job_id, "operation": operation, "status": "completed",
                    "tool": "scanner", "tool_version": "v" * 60,
                    "scanned_file_count": 1, "scanned_bytes": 12,
                    "summary": {"finding_count": 0, "findings": []},
                }
            backend._call_worker = oversized_worker
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                    scan_job_id="owner-scan-version-limit",
                )
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_private_worker_failure_never_calls_approval_policy(self):
        payload = make_zip()
        with tempfile.TemporaryDirectory() as temp:
            backend, _ = self.make_backend(Path(temp))
            def unavailable(*_args):
                raise SourceArchiveScanError("scanner unavailable")
            backend._call_worker = unavailable
            with self.assertRaises(SourceArchiveScanError):
                backend.scan(
                    io.BytesIO(payload), expected_sha256=hashlib.sha256(payload).hexdigest(),
                    scan_job_id="owner-scan-worker-failure",
                )
            self.assertFalse(hasattr(self, "policy_report"))
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_worker_url_requires_private_https(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(SourceScannerConfigurationError):
                SourceArchiveScannerBackend(
                    workspace_root=temp, worker_url="http://worker.internal",
                    worker_token="t" * 40, verdict_policy=lambda _: "rejected",
                )


if __name__ == "__main__":
    unittest.main()
