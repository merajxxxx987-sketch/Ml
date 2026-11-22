import os
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("WORKER_TOKEN", "test-worker-token")
from fastapi import HTTPException
from app import JobRequest, probe_tools, resolve_job_input, run_job, WORKSPACE_ROOT


class WorkerSafetyTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        with self.assertRaises(HTTPException):
            resolve_job_input(uuid.uuid4(), "../../etc/passwd")

    def test_rejects_non_apk(self):
        job_id = uuid.uuid4()
        root = WORKSPACE_ROOT / str(job_id)
        root.mkdir(parents=True, exist_ok=True)
        file_path = root / "source.txt"
        file_path.write_text("not an apk")
        try:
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

    def test_probe_is_a_real_executable_lookup(self):
        with patch("app.shutil.which", return_value=None):
            result = probe_tools()
        self.assertEqual(result["tools"]["jadx"]["availability"], "missing")


if __name__ == "__main__":
    unittest.main()
