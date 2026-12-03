import os
import json
import tempfile
import unittest
import uuid
import zipfile
import subprocess
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("WORKER_TOKEN", "test-worker-token")
from fastapi import HTTPException
from app import JobRequest, probe_tools, require_worker_token, resolve_job_input, run_job, WORKSPACE_ROOT, cancel_running_job


class WorkerSafetyTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        with self.assertRaises(HTTPException):
            resolve_job_input(uuid.uuid4(), "../../etc/passwd")

    def test_rejects_non_apk(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir(parents=True)
            file_path = root / "source.txt"
            file_path.write_text("not an apk")
            try:
                with patch("app.WORKSPACE_ROOT", Path(temp)):
                    with self.assertRaises(HTTPException) as error:
                        run_job(JobRequest(job_id=job_id, operation="apk.inspect", input_path="source.txt"))
                self.assertEqual(error.exception.status_code, 415)
            finally:
                file_path.unlink(missing_ok=True)
                root.rmdir()

    def test_inspects_apk_archive_without_executing_it(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "sample.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest-placeholder")
                archive.writestr("classes.dex", b"dex-placeholder")
            with patch("app.WORKSPACE_ROOT", Path(temp)):
                result = run_job(JobRequest(job_id=job_id, operation="apk.inspect", input_path="sample.apk"))
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["apk"]["has_android_manifest"])
            self.assertEqual(result["apk"]["entry_count"], 2)


    def test_rejects_zip_slip_paths_inside_apk(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "unsafe.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
                archive.writestr("../outside.txt", b"unsafe")
            with patch("app.WORKSPACE_ROOT", Path(temp)):
                with self.assertRaises(HTTPException) as error:
                    run_job(JobRequest(job_id=job_id, operation="apk.inspect", input_path=apk.name))
            self.assertEqual(error.exception.status_code, 422)

    def test_rejects_high_ratio_zip_bomb_inside_apk(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "bomb.apk"
            with zipfile.ZipFile(apk, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
                archive.writestr("assets/repeated.bin", b"0" * 256_000)
            with patch("app.WORKSPACE_ROOT", Path(temp)):
                with self.assertRaises(HTTPException) as error:
                    run_job(JobRequest(job_id=job_id, operation="apk.inspect", input_path=apk.name))
            self.assertEqual(error.exception.status_code, 413)

    def test_rejects_zip_named_apk_without_android_manifest(self):
        for operation in ("apk.inspect", "apk.decompile", "apk.decode_resources"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as temp:
                job_id = uuid.uuid4()
                root = Path(temp) / str(job_id)
                root.mkdir()
                apk = root / "not-an-apk.apk"
                with zipfile.ZipFile(apk, "w") as archive:
                    archive.writestr("readme.txt", "not an Android package")
                request = JobRequest(job_id=job_id, operation=operation, input_path=apk.name)
                with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value="/usr/bin/fake-tool"):
                    with self.assertRaises(HTTPException) as error:
                        run_job(request)
                self.assertEqual(error.exception.status_code, 422)

    def test_rejects_symlink_input(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            outside = Path(temp) / "outside.apk"
            outside.write_bytes(b"not a real apk")
            link = root / "input.apk"
            link.symlink_to(outside)
            with patch("app.WORKSPACE_ROOT", Path(temp)):
                with self.assertRaises(HTTPException):
                    resolve_job_input(job_id, "input.apk")

    def test_worker_token_is_required(self):
        require_worker_token("Bearer test-worker-token")
        with self.assertRaises(HTTPException) as error:
            require_worker_token("Bearer wrong-token")
        self.assertEqual(error.exception.status_code, 401)

    def test_decompile_requires_jadx_in_worker_image(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "sample.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
            request = JobRequest(job_id=job_id, operation="apk.decompile", input_path="sample.apk")
            with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value=None):
                with self.assertRaises(HTTPException) as error:
                    run_job(request)
            self.assertEqual(error.exception.status_code, 503)

    def test_jadx_operation_uses_fixed_argument_list(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "sample.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
            request = JobRequest(job_id=job_id, operation="apk.decompile", input_path="sample.apk")
            completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
            with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value="/usr/bin/jadx"), patch("app._run_limited", return_value=completed) as run:
                result = run_job(request)
            self.assertEqual(result["tool"], "jadx")
            self.assertEqual(run.call_args.args[1], ["/usr/bin/jadx", "--output-dir", str(root / "jadx-output"), str(apk)])

    def test_apktool_operation_uses_fixed_argument_list(self):
        with tempfile.TemporaryDirectory() as temp:
            job_id = uuid.uuid4()
            root = Path(temp) / str(job_id)
            root.mkdir()
            apk = root / "sample.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"manifest")
            request = JobRequest(job_id=job_id, operation="apk.decode_resources", input_path="sample.apk")
            completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
            with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value="/usr/local/bin/apktool"), patch("app._run_limited", return_value=completed) as run:
                result = run_job(request)
            self.assertEqual(result["tool"], "apktool")
            self.assertEqual(run.call_args.args[1], ["/usr/local/bin/apktool", "d", "-f", "-o", str(root / "apktool-output"), str(apk)])

    def test_probe_is_a_real_executable_lookup(self):
        with patch("app.shutil.which", return_value=None):
            result = probe_tools()
        self.assertEqual(result["tools"]["jadx"]["availability"], "missing")
        self.assertEqual(result["tools"]["jadx"]["toolId"], "jadx")
        self.assertIsInstance(result["tools"]["jadx"]["checkedAt"], str)
        self.assertIsInstance(result["checkedAt"], str)

    def test_probe_uses_cli_specific_version_commands(self):
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="version", stderr="")
        with patch("app.shutil.which", side_effect=lambda executable: f"/usr/bin/{executable}"), patch("app.subprocess.run", return_value=completed) as run:
            probe_tools()
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn(["/usr/bin/adb", "version"], commands)
        self.assertIn(["/usr/bin/gitleaks", "version"], commands)



    def test_cancel_endpoint_terminates_registered_process_group(self):
        from unittest.mock import Mock
        job_id = uuid.uuid4()
        process = Mock()
        with patch("app._ACTIVE_PROCESSES", {str(job_id): process}):
            with patch("app._CANCELLED_JOBS", set()):
                with patch("app._terminate_process") as terminate:
                    result = cancel_running_job(job_id)
        self.assertTrue(result["cancelled"])
        self.assertFalse(result["running"])
        terminate.assert_called_once_with(process)

    def test_process_limits_are_applied_before_tool_execution(self):
        from app import _apply_process_limits
        with patch("app.resource.setrlimit") as setrlimit:
            _apply_process_limits()
        self.assertGreaterEqual(setrlimit.call_count, 5)

    def test_security_scan_operations_use_fixed_commands_and_redact_secrets(self):
        operations = [
            ("source.semgrep", "/usr/bin/semgrep", ["scan", "--json", "--metrics=off", "--quiet",
                "--config", "/opt/uaa-rules/semgrep.yml", "--no-git-ignore"]),
            ("secrets.gitleaks", "/usr/bin/gitleaks", ["detect", "--no-banner", "--no-color", "--redact=100", "--report-format", "json"]),
            ("filesystem.trivy", "/usr/bin/trivy", ["fs", "--quiet", "--offline-scan", "--skip-db-update", "--skip-java-db-update", "--format", "json", "--scanners", "vuln,misconfig,secret,license"]),
        ]
        for operation, binary, expected_prefix in operations:
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as temp:
                job_id = uuid.uuid4()
                root = Path(temp) / str(job_id)
                source = root / "source"
                source.mkdir(parents=True)
                (source / "main.py").write_text("print('hello')\n")
                request = JobRequest(job_id=job_id, operation=operation, input_path="source")
                completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
                with patch("app.WORKSPACE_ROOT", Path(temp)), \
                     patch("app.shutil.which", return_value=binary), \
                     patch("app._scanner_version", return_value="1.0.0"), \
                     patch("app._run_limited", return_value=completed) as run, \
                     patch("app._scan_summary", return_value={"finding_count": 0}):
                    result = run_job(request)
                self.assertEqual(result["tool"], operation.split(".")[-1] if operation != "filesystem.trivy" else "trivy")
                command = run.call_args.args[1]
                self.assertEqual(command[:1 + len(expected_prefix)], [binary, *expected_prefix])
                if operation == "secrets.gitleaks":
                    self.assertIn("--redact=100", command)

    def test_security_scan_rejects_symlinked_source_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            root.mkdir()
            outside = Path(temp) / "outside.txt"
            outside.write_text("secret")
            (root / "linked.txt").symlink_to(outside)
            from app import _scan_tree_limits
            with self.assertRaises(HTTPException):
                _scan_tree_limits(root)


    def test_malformed_scanner_report_structures_return_controlled_errors(self):
        from app import _scan_summary
        cases = [
            ("source.semgrep", json.dumps({"results": "not-a-list"})),
            ("source.semgrep", json.dumps({"results": [{"extra": "bad"}]})),
            ("secrets.gitleaks", json.dumps({"secret": "not-a-list"})),
            ("secrets.gitleaks", json.dumps(["not-an-object"])),
            ("filesystem.trivy", json.dumps({"Results": [{"Secrets": "not-a-list"}]})),
            ("filesystem.trivy", json.dumps({"Results": ["not-an-object"]})),
        ]
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "report.json"
            for operation, payload in cases:
                with self.subTest(operation=operation, payload=payload):
                    report.write_text(payload)
                    with self.assertRaises(HTTPException) as error:
                        _scan_summary(operation, report)
                    self.assertEqual(error.exception.status_code, 422)

    def test_gitleaks_stderr_is_suppressed_before_response(self):
        from app import run_security_scan
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            source.mkdir()
            (source / "main.py").write_text("print('safe')")
            request = JobRequest(job_id=uuid.uuid4(), operation="secrets.gitleaks", input_path="source")
            completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
            def fake_run(job_id, command, **kwargs):
                kwargs["stderr_file"].write(b"LEAKED_SECRET_SHOULD_NOT_RETURN")
                report_path = Path(command[command.index("--report-path") + 1])
                report_path.write_text("[]")
                return completed
            with patch("app.shutil.which", return_value="/usr/bin/gitleaks"), \
                 patch("app._scanner_version", return_value="8.30.0"), \
                 patch("app._run_limited", side_effect=fake_run):
                result = run_security_scan(source, request)
            self.assertNotIn("LEAKED_SECRET_SHOULD_NOT_RETURN", str(result))
            self.assertIn("suppressed", result["stderr"])

    def test_gitleaks_summary_never_returns_secret_values(self):
        from app import _scan_summary
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "report.json"
            report.write_text(json.dumps([{
                "RuleID": "generic-api-key", "File": "config.env", "StartLine": 3,
                "Secret": "EXAMPLE_SECRET_VALUE_SHOULD_NOT_LEAK"
            }]))
            result = _scan_summary("secrets.gitleaks", report)
            self.assertFalse(result["secret_values_returned"])
            self.assertNotIn("Secret", str(result))
            self.assertNotIn("EXAMPLE_SECRET_VALUE_SHOULD_NOT_LEAK", str(result))


if __name__ == "__main__":
    unittest.main()
