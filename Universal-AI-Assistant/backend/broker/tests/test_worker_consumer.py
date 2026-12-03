import hashlib
import io
import tempfile
import time
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from artifact_store import ArtifactAccessDenied, ArtifactStore
from job_store import BrokerError, Job, Lease
from worker_consumer import (
    ConsumerError,
    DurableWorkerConsumer,
    _prepare_workspace,
    _validate_worker_endpoint,
)


class FakeArtifacts:
    max_apk_bytes = 1024 * 1024
    max_archive_bytes = 1024 * 1024
    max_archive_entries = 100
    max_expanded_bytes = 2 * 1024 * 1024
    max_compression_ratio = 200

    def __init__(self, data: bytes, kind: str = "apk"):
        self.data = data
        self.kind = kind
        self.digest = hashlib.sha256(data).hexdigest()

    def get_metadata(self, *, artifact_id, actor_id, workspace_id):
        return SimpleNamespace(
            kind=self.kind, status="approved", sha256=self.digest,
            size_bytes=len(self.data),
        )

    @contextmanager
    def open_for_worker(self, *, artifact_id, actor_id, workspace_id):
        yield io.BytesIO(self.data)


class FakeJobs:
    def __init__(self, job):
        self.lease = Lease(job, "consumer-test", "opaque-lease-token", "2099-01-01T00:00:00+00:00")
        self.status = "leased"
        self.completed = None
        self.failed = None
        self.renewals = 0

    def claim_next(self, *, worker_id, lease_seconds):
        return self.lease

    def mark_running(self, **kwargs):
        self.status = "running"

    def get_job(self, *, job_id, actor_id):
        return SimpleNamespace(status=self.status)

    def renew_lease(self, **kwargs):
        self.renewals += 1
        return self.lease

    def complete(self, *, result, **kwargs):
        self.completed = result
        self.status = "succeeded"

    def fail(self, *, error_code, **kwargs):
        self.failed = error_code
        self.status = "failed"


class WorkerConsumerTests(unittest.TestCase):
    def make_job(self, data):
        return Job(
            job_id="d2d4d55e-3a84-4f83-9ac2-6a2b7d15f2a1",
            actor_id="owner", workspace_id="personal", operation="apk.inspect",
            artifact_id="artifact", input_sha256=hashlib.sha256(data).hexdigest(),
            status="queued", attempt=0, created_at="now", updated_at="now",
        )

    def test_reverse_output_is_packaged_as_quarantined_owner_artifact(self):
        data = b"apk-input"
        job = self.make_job(data)
        job = Job(**{**job.__dict__, "operation": "apk.decompile"})
        jobs = FakeJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = ArtifactStore(root / "objects", root / "artifacts.sqlite3",
                                  max_archive_bytes=1024 * 1024,
                                  max_expanded_bytes=2 * 1024 * 1024,
                                  max_archive_entries=100)
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=store, worker_url="https://worker.internal",
                worker_token="x" * 32, reverse_worker_url="https://reverse.internal",
                reverse_worker_token="r" * 32, workspace_root=root / "workspaces",
                worker_id="consumer-test", heartbeat_interval=1,
            )
            job_dir = _prepare_workspace(root / "workspaces", job.job_id)
            output = job_dir / "jadx-output"
            output.mkdir()
            (output / "sources").mkdir()
            (output / "sources" / "Main.java").write_text("class Main {}")
            (output / "resources.arsc").write_bytes(b"resources")
            result = {"output_directory": "jadx-output", "output_file_count": 2}
            saved = consumer._ingest_reverse_output(jobs.lease, result)
            self.assertEqual(saved["status"], "quarantined")
            self.assertEqual(saved["kind"], "source_archive")
            self.assertEqual(saved["name"], "jadx-output.zip")
            metadata = store.get_metadata(
                artifact_id=saved["artifact_id"], actor_id="owner", workspace_id="personal")
            self.assertEqual(metadata.sha256, saved["sha256"])
            with self.assertRaises(ArtifactAccessDenied):
                store.open_for_worker(
                    artifact_id=saved["artifact_id"], actor_id="owner", workspace_id="personal")
            with store._open_object(metadata.artifact_id + ".zip") as archive_file:
                with zipfile.ZipFile(archive_file) as archive:
                    self.assertEqual(set(archive.namelist()),
                                     {"sources/Main.java", "resources.arsc"})

    def test_reverse_output_rejects_symlinks_and_worker_count_mismatch(self):
        data = b"apk-input"
        job = self.make_job(data)
        job = Job(**{**job.__dict__, "operation": "apk.decompile"})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = ArtifactStore(root / "objects", root / "artifacts.sqlite3",
                                  max_archive_bytes=1024 * 1024)
            consumer = DurableWorkerConsumer(
                jobs=FakeJobs(job), artifacts=store, worker_url="https://worker.internal",
                worker_token="x" * 32, reverse_worker_url="https://reverse.internal",
                reverse_worker_token="r" * 32, workspace_root=root / "workspaces",
                worker_id="consumer-test", heartbeat_interval=1,
            )
            job_dir = _prepare_workspace(root / "workspaces", job.job_id)
            output = job_dir / "jadx-output"
            output.mkdir()
            (output / "Main.java").write_text("class Main {}")
            with self.assertRaises(ConsumerError):
                consumer._ingest_reverse_output(
                    FakeJobs(job).lease,
                    {"output_directory": "jadx-output", "output_file_count": 2})
            (output / "escape").symlink_to(root / "outside")
            with self.assertRaises(ConsumerError):
                consumer._ingest_reverse_output(
                    FakeJobs(job).lease,
                    {"output_directory": "jadx-output", "output_file_count": 1})

    def test_reverse_output_enforces_archive_entry_and_expanded_byte_limits(self):
        cases = (
            ("entry_count", [("A.java", b"a"), ("B.java", b"b")],
             "reverse_output_file_count_limit"),
            ("expanded_bytes", [("Large.java", b"12345")],
             "reverse_output_expanded_size_limit"),
        )
        for case_name, files, expected_error in cases:
            with self.subTest(case=case_name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                job = self.make_job(b"apk-input")
                job = Job(**{**job.__dict__, "operation": "apk.decompile"})
                store = ArtifactStore(
                    root / "objects", root / "artifacts.sqlite3",
                    max_archive_bytes=1024 * 1024,
                    max_expanded_bytes=4,
                    max_archive_entries=1,
                )
                consumer = DurableWorkerConsumer(
                    jobs=FakeJobs(job), artifacts=store,
                    worker_url="https://worker.internal", worker_token="x" * 32,
                    reverse_worker_url="https://reverse.internal",
                    reverse_worker_token="r" * 32,
                    workspace_root=root / "workspaces",
                    worker_id="consumer-test", heartbeat_interval=1,
                )
                job_dir = _prepare_workspace(root / "workspaces", job.job_id)
                output = job_dir / "jadx-output"
                output.mkdir()
                for name, content in files:
                    (output / name).write_bytes(content)
                with self.assertRaisesRegex(ConsumerError, expected_error):
                    consumer._ingest_reverse_output(
                        FakeJobs(job).lease,
                        {"output_directory": "jadx-output",
                         "output_file_count": len(files)},
                    )

    def test_persisted_worker_result_never_contains_raw_stdout_or_stderr(self):

        payload = {
            "status": "completed", "job_id": "job",
            "operation": "apk.decompile", "tool": "jadx",
            "output_directory": "jadx-output", "output_file_count": 12,
            "stdout": "possibly sensitive source text",
            "stderr": "possibly sensitive diagnostic",
        }
        result = DurableWorkerConsumer._safe_result("apk.decompile", payload)
        self.assertEqual(result, {
            "operation": "apk.decompile", "tool": "jadx",
            "output_directory": "jadx-output", "output_file_count": 12,
        })
        self.assertNotIn("stdout", result)
        self.assertNotIn("stderr", result)

    def test_safe_result_rejects_worker_selected_output_paths_and_invalid_counts(self):
        valid = {"operation": "apk.decompile", "tool": "jadx",
                 "output_directory": "jadx-output", "output_file_count": 3}
        for payload in (
            {**valid, "output_directory": "../../private"},
            {**valid, "output_file_count": True},
            {**valid, "output_file_count": 100001},
            {**valid, "tool": "apktool"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ConsumerError):
                DurableWorkerConsumer._safe_result("apk.decompile", payload)

    def test_safe_result_keeps_only_bounded_redacted_scan_findings(self):
        payload = {
            "operation": "secrets.gitleaks", "tool": "gitleaks",
            "tool_version": "8.24.0", "scanned_file_count": 4, "scanned_bytes": 120,
            "summary": {"finding_count": 1, "findings": [
                {"rule_id": "generic-api-key", "path": "src/config.py",
                 "line": 8, "severity": "secret", "redacted": True,
                 "secret": "must-not-be-persisted"}
            ]},
            "stderr": "sensitive diagnostics",
        }
        result = DurableWorkerConsumer._safe_result("secrets.gitleaks", payload)
        self.assertEqual(result["summary"]["findings"], [{
            "rule_id": "generic-api-key", "path": "src/config.py",
            "line": 8, "severity": "secret", "redacted": True,
        }])
        self.assertNotIn("stderr", result)
        self.assertNotIn("secret", result["summary"]["findings"][0])

    def test_safe_result_rejects_unbounded_scan_metadata(self):
        payload = {
            "operation": "source.semgrep", "tool": "semgrep",
            "tool_version": "1.0", "scanned_file_count": 2, "scanned_bytes": 10,
            "summary": {"finding_count": 1, "error_count": 0,
                        "findings": [{"path": "x" * 2048}]},
        }
        with self.assertRaises(ConsumerError):
            DurableWorkerConsumer._safe_result("source.semgrep", payload)

    def test_safe_result_validates_apk_inspection_metadata(self):
        payload = {
            "operation": "apk.inspect",
            "artifact": {"name": "input.apk", "size_bytes": 4096,
                         "sha256": "a" * 64},
            "apk": {"entry_count": 12, "has_android_manifest": True,
                    "sample_entries": ["AndroidManifest.xml", "classes.dex"]},
            "stdout": "ignored",
        }
        result = DurableWorkerConsumer._safe_result("apk.inspect", payload)
        self.assertEqual(result["artifact"]["sha256"], "a" * 64)
        self.assertNotIn("stdout", result)
        for bad in (
            {**payload, "artifact": {**payload["artifact"], "name": "../escape.apk"}},
            {**payload, "apk": {**payload["apk"], "entry_count": True}},
            {**payload, "apk": {**payload["apk"], "has_android_manifest": 1}},
        ):
            with self.subTest(payload=bad), self.assertRaises(ConsumerError):
                DurableWorkerConsumer._safe_result("apk.inspect", bad)

    def test_worker_response_must_match_leased_job_and_operation(self):
        job_id = "d2d4d55e-3a84-4f83-9ac2-6a2b7d15f2a1"
        valid = {
            "status": "completed", "job_id": job_id,
            "operation": "apk.inspect", "apk": {"ok": True},
        }
        self.assertEqual(
            DurableWorkerConsumer._validate_worker_payload(valid, job_id, "apk.inspect"),
            valid,
        )
        for payload in (
            {**valid, "job_id": "other-job"},
            {**valid, "operation": "apk.decompile"},
            {key: value for key, value in valid.items() if key != "job_id"},
            {key: value for key, value in valid.items() if key != "operation"},
            {"status": "unknown", "job_id": job_id, "operation": "apk.inspect"},
        ):
            with self.subTest(payload=payload), self.assertRaises(ConsumerError):
                DurableWorkerConsumer._validate_worker_payload(payload, job_id, "apk.inspect")

    def test_worker_endpoint_requires_private_https_or_local_http(self):
        self.assertEqual(
            _validate_worker_endpoint("https://worker.internal", "x" * 32),
            "https://worker.internal",
        )
        self.assertEqual(
            _validate_worker_endpoint("http://127.0.0.1:8080", "x" * 32),
            "http://127.0.0.1:8080",
        )
        for url in (
            "http://worker.internal", "https://user:pass@worker.internal",
            "https://worker.internal/path", "https://worker.internal?next=x",
        ):
            with self.subTest(url=url), self.assertRaises(ConsumerError):
                _validate_worker_endpoint(url, "x" * 32)

    def test_specialist_operations_route_to_their_own_private_worker(self):
        data = b"apk"
        job = self.make_job(data)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=FakeJobs(job), artifacts=FakeArtifacts(data),
                worker_url="https://general.internal", worker_token="g" * 32,
                reverse_worker_url="https://reverse.internal", reverse_worker_token="r" * 32,
                source_worker_url="https://security.internal", source_worker_token="s" * 32,
                workspace_root=temp, worker_id="consumer-test", heartbeat_interval=1,
            )
            self.assertEqual(
                consumer._worker_endpoint_for_operation("apk.inspect"),
                ("https://general.internal", "g" * 32),
            )
            self.assertEqual(
                consumer._worker_endpoint_for_operation("apk.decompile"),
                ("https://reverse.internal", "r" * 32),
            )
            self.assertEqual(
                consumer._worker_endpoint_for_operation("source.semgrep"),
                ("https://security.internal", "s" * 32),
            )

    def test_missing_specialist_worker_fails_closed(self):
        data = b"apk"
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=FakeJobs(self.make_job(data)), artifacts=FakeArtifacts(data),
                worker_url="https://general.internal", worker_token="g" * 32,
                workspace_root=temp, worker_id="consumer-test", heartbeat_interval=1,
            )
            with self.assertRaises(ConsumerError):
                consumer._worker_endpoint_for_operation("apk.decompile")
            with self.assertRaises(ConsumerError):
                consumer._worker_endpoint_for_operation("source.semgrep")

    def test_workspace_rejects_symlink_root_and_parent(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "linked"
            root.symlink_to(base, target_is_directory=True)
            with self.assertRaises(ConsumerError):
                _prepare_workspace(root, "d2d4d55e-3a84-4f83-9ac2-6a2b7d15f2a1")
            nested = root / "workspaces"
            with self.assertRaises(ConsumerError):
                _prepare_workspace(nested, "d2d4d55e-3a84-4f83-9ac2-6a2b7d15f2a1")

    def test_staged_workspace_is_shared_with_worker_group(self):
        with tempfile.TemporaryDirectory() as temp:
            job_dir = _prepare_workspace(
                Path(temp), "d2d4d55e-3a84-4f83-9ac2-6a2b7d15f2a1"
            )
            self.assertEqual(job_dir.stat().st_mode & 0o2770, 0o2770)

    def test_consumer_stages_verified_apk_and_completes_job(self):
        data = b"approved-apk-bytes"
        job = self.make_job(data)
        jobs = FakeJobs(job)
        artifacts = FakeArtifacts(data)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=artifacts, worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                heartbeat_interval=1,
            )
            observed = {}

            def fake_invoke(job_id, operation, input_path):
                staged = Path(temp) / job_id / input_path
                observed["bytes"] = staged.read_bytes()
                observed["operation"] = operation
                return {
                    "status": "completed", "job_id": job_id, "operation": operation,
                    "artifact": {"name": "input.apk", "size_bytes": len(data),
                                 "sha256": hashlib.sha256(data).hexdigest()},
                    "apk": {"entry_count": 1, "has_android_manifest": True,
                            "sample_entries": ["AndroidManifest.xml"]},
                    "stderr": "raw-secret-log",
                }

            consumer._invoke_worker = fake_invoke
            self.assertTrue(consumer.run_once())
            self.assertEqual(observed["bytes"], data)
            self.assertEqual(observed["operation"], "apk.inspect")
            self.assertEqual(jobs.completed["operation"], "apk.inspect")
            self.assertEqual(jobs.completed["artifact"]["sha256"], hashlib.sha256(data).hexdigest())
            self.assertNotIn("stderr", jobs.completed)
            self.assertEqual(jobs.status, "succeeded")
            self.assertFalse((Path(temp) / job.job_id).exists())

    def test_consumer_renews_lease_during_long_worker_call(self):
        data = b"approved-apk-bytes"
        job = self.make_job(data)
        jobs = FakeJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=FakeArtifacts(data), worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                heartbeat_interval=0.01, lease_seconds=30,
            )

            def slow_worker(*args):
                time.sleep(0.06)
                return {
                    "status": "completed", "job_id": job.job_id, "operation": "apk.inspect",
                    "artifact": {"name": "input.apk", "size_bytes": len(data),
                                 "sha256": hashlib.sha256(data).hexdigest()},
                    "apk": {"entry_count": 1, "has_android_manifest": True,
                            "sample_entries": ["AndroidManifest.xml"]},
                }

            consumer._invoke_worker = slow_worker
            self.assertTrue(consumer.run_once())
            self.assertGreaterEqual(jobs.renewals, 1)
            self.assertEqual(jobs.status, "succeeded")

    def test_consumer_relays_cancel_when_lease_renewal_is_rejected(self):
        data = b"approved-apk-bytes"
        job = self.make_job(data)

        class LeaseLostJobs(FakeJobs):
            def renew_lease(self, **kwargs):
                raise BrokerError("lease no longer active")

        jobs = LeaseLostJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=FakeArtifacts(data), worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                heartbeat_interval=0.01, lease_seconds=30,
            )
            relayed = []
            consumer._relay_cancel = lambda job_id, operation: relayed.append((job_id, operation))
            consumer._invoke_worker = lambda *args: (time.sleep(0.04) or {
                "status":"completed", "job_id":job.job_id, "operation":"apk.inspect"
            })
            self.assertTrue(consumer.run_once())
            self.assertEqual(relayed, [(job.job_id, "apk.inspect")])
            self.assertIsNone(jobs.completed)

    def test_consumer_relays_owner_cancellation_without_completing_job(self):
        data = b"approved-apk-bytes"
        job = self.make_job(data)

        class CancelledJobs(FakeJobs):
            def __init__(self, job):
                super().__init__(job)
                self.reads = 0

            def get_job(self, *, job_id, actor_id):
                self.reads += 1
                # First check occurs before dispatch; cancellation arrives during worker execution.
                return SimpleNamespace(status="running" if self.reads == 1 else "cancelled")

        jobs = CancelledJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=FakeArtifacts(data), worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                heartbeat_interval=0.01, lease_seconds=30,
            )
            relayed = []
            consumer._relay_cancel = lambda job_id, operation: relayed.append((job_id, operation))
            # Keep staging out of this timing-sensitive test so the first status
            # read is deterministically before dispatch and the second during execution.
            consumer._stage_with_heartbeat = lambda _lease: "input.apk"
            consumer._invoke_worker = lambda *args: (
                time.sleep(0.08) or {
                    "status": "completed", "job_id": job.job_id, "operation": "apk.inspect"
                }
            )
            self.assertTrue(consumer.run_once())
            self.assertEqual(relayed, [(job.job_id, "apk.inspect")])
            self.assertIsNone(jobs.completed)
            self.assertIsNone(jobs.failed)

    def test_lease_heartbeat_continues_during_large_artifact_staging(self):
        data = b"approved-apk-bytes"
        job = self.make_job(data)
        jobs = FakeJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=FakeArtifacts(data),
                worker_url="https://worker.internal", worker_token="x" * 32,
                workspace_root=temp, worker_id="consumer-test",
                lease_seconds=5, heartbeat_interval=0.01,
            )
            def slow_stage(_lease):
                time.sleep(0.08)
                return "input.apk"
            consumer._stage_approved_artifact = slow_stage
            consumer._invoke_worker = lambda job_id, operation, _path: {
                "status": "completed", "job_id": job_id, "operation": operation,
                "artifact": {
                    "name": "input.apk",
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size_bytes": len(data),
                },
                "apk": {
                    "entry_count": 1,
                    "has_android_manifest": True,
                    "sample_entries": ["AndroidManifest.xml"],
                },
            }
            self.assertTrue(consumer.run_once())
            self.assertGreaterEqual(jobs.renewals, 1)
            self.assertEqual(jobs.status, "succeeded")

    def test_consumer_safely_stages_approved_source_archive_and_runs_scan(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("src/main.py", "print('safe')")
        data = payload.getvalue()
        job = self.make_job(data)
        job = Job(**{**job.__dict__, "operation": "source.semgrep"})
        jobs = FakeJobs(job)
        artifacts = FakeArtifacts(data, kind="source_archive")
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=artifacts, worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                source_worker_url="https://security.internal", source_worker_token="s" * 32,
                heartbeat_interval=1,
            )
            observed = {}

            def fake_invoke(job_id, operation, input_path):
                staged = Path(temp) / job_id / input_path / "src" / "main.py"
                observed["content"] = staged.read_text()
                observed["operation"] = operation
                return {"status": "completed", "job_id": job_id, "operation": operation,
                        "tool": "semgrep", "tool_version": "1.0",
                        "scanned_file_count": 1, "scanned_bytes": 14,
                        "summary": {"finding_count": 0, "error_count": 0, "findings": []}}

            consumer._invoke_worker = fake_invoke
            self.assertTrue(consumer.run_once())
            self.assertEqual(observed["content"], "print('safe')")
            self.assertEqual(observed["operation"], "source.semgrep")
            self.assertEqual(jobs.completed["operation"], "source.semgrep")
            self.assertFalse((Path(temp) / job.job_id).exists())

    def test_consumer_fails_closed_for_source_archive_operations(self):
        data = b"source-archive"
        job = self.make_job(data)
        job = Job(**{**job.__dict__, "operation": "source.semgrep"})
        jobs = FakeJobs(job)
        with tempfile.TemporaryDirectory() as temp:
            consumer = DurableWorkerConsumer(
                jobs=jobs, artifacts=FakeArtifacts(data), worker_url="https://worker.internal",
                worker_token="x" * 32, workspace_root=temp, worker_id="consumer-test",
                heartbeat_interval=1,
            )
            self.assertTrue(consumer.run_once())
            self.assertEqual(jobs.failed, "worker_execution_failed")
            self.assertFalse((Path(temp) / job.job_id).exists())


if __name__ == "__main__":
    unittest.main()
