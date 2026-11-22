import os
import tempfile
import unittest
import uuid
import zipfile
import subprocess
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("WORKER_TOKEN", "test-worker-token")
from fastapi import HTTPException
from app import JobRequest, probe_tools, require_worker_token, resolve_job_input, run_job, WORKSPACE_ROOT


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
            with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value="/usr/bin/jadx"), patch("app.subprocess.run", return_value=completed) as run:
                result = run_job(request)
            self.assertEqual(result["tool"], "jadx")
            self.assertEqual(run.call_args.args[0], ["/usr/bin/jadx", "--output-dir", str(root / "jadx-output"), str(apk)])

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
            with patch("app.WORKSPACE_ROOT", Path(temp)), patch("app.shutil.which", return_value="/usr/local/bin/apktool"), patch("app.subprocess.run", return_value=completed) as run:
                result = run_job(request)
            self.assertEqual(result["tool"], "apktool")
            self.assertEqual(run.call_args.args[0], ["/usr/local/bin/apktool", "d", "-f", "-o", str(root / "apktool-output"), str(apk)])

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


if __name__ == "__main__":
    unittest.main()
