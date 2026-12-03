from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
import importlib.util
from unittest.mock import patch

import httpx
from fastapi import HTTPException

import worker_bridge


# Load the actual isolated worker application for an in-process gateway → worker contract test.
_WORKER_APP_PATH = Path(__file__).resolve().parents[2] / "worker" / "app.py"
_WORKER_SPEC = importlib.util.spec_from_file_location("uaa_worker_e2e_app", _WORKER_APP_PATH)
worker_app = importlib.util.module_from_spec(_WORKER_SPEC)
assert _WORKER_SPEC and _WORKER_SPEC.loader
sys.modules[_WORKER_SPEC.name] = worker_app
_WORKER_SPEC.loader.exec_module(worker_app)


class WorkerBridgeTests(unittest.TestCase):
    def test_missing_worker_secret_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException) as raised:
                worker_bridge._config()
        self.assertEqual(raised.exception.status_code, 503)

    def test_worker_url_must_be_https_and_cannot_contain_userinfo_or_paths(self):
        for url in ("http://worker.example", "https://user:pass@worker.example", "https://worker.example/private"):
            with patch.dict(os.environ, {"UAA_WORKER_URL": url, "UAA_WORKER_TOKEN": "x" * 40}, clear=True):
                with self.assertRaises(HTTPException):
                    worker_bridge._config()

    def test_probe_uses_only_private_server_token_and_filters_unknown_tools(self):
        captured = {}

        class FakeResponse:
            content = b'{"tools":{}}'
            def raise_for_status(self): return None
            def json(self):
                return {
                    "tools": {
                        "jadx": {"toolId":"jadx","availability":"available","version":"1.5.2","checkedAt":"2026-11-22T00:00:00Z"},
                        "adb": {"toolId":"adb","availability":"missing","version":None,"checkedAt":"2026-11-22T00:00:00Z"},
                        "evil-shell": {"toolId":"evil-shell","availability":"available","version":"x","checkedAt":"now"},
                    },
                    "checkedAt":"2026-11-22T00:00:00Z",
                }

        class FakeClient:
            def __init__(self, **kwargs): captured["client"] = kwargs
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            async def get(self, url, *, headers):
                captured.update(url=url,headers=headers)
                return FakeResponse()

        with patch.dict(os.environ, {
            "UAA_WORKER_URL":"https://worker.example",
            "UAA_WORKER_TOKEN":"private-worker-token-that-is-long-enough-123",
        }, clear=True):
            with patch.object(worker_bridge.httpx, "AsyncClient", FakeClient):
                result = asyncio.run(worker_bridge.probe_tools())
        self.assertTrue(result["configured"])
        self.assertEqual(set(result["tools"]), {"jadx","adb"})
        self.assertEqual(result["tools"]["jadx"]["availability"],"available")
        self.assertEqual(captured["url"],"https://worker.example/v1/tools/probe")
        self.assertEqual(captured["headers"]["Authorization"],"Bearer private-worker-token-that-is-long-enough-123")
        self.assertNotIn("private-worker-token",str(result))

    def test_typed_job_dispatch_uses_private_token_and_no_shell_command(self):
        captured = {}
        class FakeResponse:
            content = b'{"job_id":"2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31","status":"completed"}'
            def raise_for_status(self): return None
            def json(self): return {"job_id":"2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31","status":"completed"}
        class FakeClient:
            def __init__(self, **kwargs): captured["client"] = kwargs
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            async def post(self, url, *, headers, json):
                captured.update(url=url, headers=headers, body=json)
                return FakeResponse()
        with patch.dict(os.environ, {
            "UAA_WORKER_URL":"https://worker.example",
            "UAA_WORKER_TOKEN":"private-worker-token-that-is-long-enough-123",
        }, clear=True):
            with patch.object(worker_bridge.httpx, "AsyncClient", FakeClient):
                result = asyncio.run(worker_bridge.run_job(
                    "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31", "apk.inspect", "uploads/app.apk"
                ))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(captured["url"], "https://worker.example/v1/jobs")
        self.assertEqual(captured["body"]["operation"], "apk.inspect")
        self.assertNotIn("command", captured["body"])
        self.assertEqual(captured["headers"]["Authorization"], "Bearer private-worker-token-that-is-long-enough-123")

    def test_cancel_job_uses_private_worker_endpoint_and_validates_result(self):
        captured = {}
        job_id = "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31"
        class FakeResponse:
            content = b'{"job_id":"2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31","cancelled":true}'
            def raise_for_status(self): return None
            def json(self): return {"job_id": job_id, "cancelled": True}
        class FakeClient:
            def __init__(self, **kwargs): captured["client"] = kwargs
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            async def post(self, url, *, headers):
                captured.update(url=url, headers=headers)
                return FakeResponse()
        with patch.dict(os.environ, {
            "UAA_WORKER_URL":"https://worker.example",
            "UAA_WORKER_TOKEN":"private-worker-token-that-is-long-enough-123",
        }, clear=True):
            with patch.object(worker_bridge.httpx, "AsyncClient", FakeClient):
                result = asyncio.run(worker_bridge.cancel_job(job_id))
        self.assertTrue(result["cancelled"])
        self.assertEqual(captured["url"], "https://worker.example/v1/jobs/" + job_id + "/cancel")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer private-worker-token-that-is-long-enough-123")

    def test_typed_job_dispatch_rejects_mismatched_job_identity_or_operation(self):
        job_id = "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31"
        for payload in (
            {"job_id":"12345678-1234-4234-8234-123456789012","status":"completed"},
            {"job_id":job_id,"status":"completed","operation":"source.semgrep"},
            {"job_id":job_id,"status":"unknown"},
            {"job_id":job_id,"status":[]},
        ):
            class FakeResponse:
                content = b"{}"
                def raise_for_status(self): return None
                def json(self): return payload
            class FakeClient:
                def __init__(self, **kwargs): pass
                async def __aenter__(self): return self
                async def __aexit__(self, *args): return False
                async def post(self, *args, **kwargs): return FakeResponse()
            with patch.dict(os.environ, {
                "UAA_WORKER_URL":"https://worker.example",
                "UAA_WORKER_TOKEN":"private-worker-token-that-is-long-enough-123",
            }, clear=True):
                with patch.object(worker_bridge.httpx, "AsyncClient", FakeClient):
                    with self.subTest(payload=payload), self.assertRaises(HTTPException) as raised:
                        asyncio.run(worker_bridge.run_job(job_id, "apk.inspect", "uploads/app.apk"))
            self.assertEqual(raised.exception.status_code, 502)

    def test_typed_job_dispatch_rejects_unknown_operation_and_traversal(self):
        with self.assertRaises(HTTPException):
            asyncio.run(worker_bridge.run_job(
                "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31", "shell.exec", "uploads/app.apk"
            ))
        with self.assertRaises(HTTPException):
            asyncio.run(worker_bridge.run_job(
                "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31", "apk.inspect", "../secret"
            ))

    def test_worker_auth_failure_is_sanitized(self):
        class FakeResponse:
            content = b"unauthorized"
            def raise_for_status(self):
                request = httpx.Request("GET","https://worker.example/v1/tools/probe")
                response = httpx.Response(401,request=request)
                raise httpx.HTTPStatusError("private details",request=request,response=response)
        class FakeClient:
            def __init__(self, **kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): return False
            async def get(self,*args,**kwargs): return FakeResponse()
        with patch.dict(os.environ, {
            "UAA_WORKER_URL":"https://worker.example",
            "UAA_WORKER_TOKEN":"private-worker-token-that-is-long-enough-123",
        }, clear=True):
            with patch.object(worker_bridge.httpx,"AsyncClient",FakeClient):
                with self.assertRaises(HTTPException) as raised:
                    asyncio.run(worker_bridge.probe_tools())
        self.assertEqual(raised.exception.status_code,502)
        self.assertNotIn("private details",raised.exception.detail)


    def test_gateway_to_real_worker_typed_apk_inspection_end_to_end(self):
        job_id = "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31"
        token = "end-to-end-private-worker-token-123456789"
        real_async_client = httpx.AsyncClient

        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            apk_dir = root / job_id / "uploads"
            apk_dir.mkdir(parents=True)
            apk_path = apk_dir / "sample.apk"
            with zipfile.ZipFile(apk_path, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"minimal-manifest")
                archive.writestr("classes.dex", b"dex\n035\0")

            expected_sha256 = __import__("hashlib").sha256(apk_path.read_bytes()).hexdigest()
            original_root, original_token = worker_app.WORKSPACE_ROOT, worker_app.WORKER_TOKEN
            worker_app.WORKSPACE_ROOT = root
            worker_app.WORKER_TOKEN = token
            try:
                def in_process_worker_client(**kwargs):
                    return real_async_client(
                        transport=httpx.ASGITransport(app=worker_app.app),
                        base_url="http://worker.local",
                        **{key: value for key, value in kwargs.items() if key != "trust_env"},
                    )

                with patch.dict(os.environ, {
                    "UAA_WORKER_URL": "http://localhost:8080",
                    "UAA_WORKER_TOKEN": token,
                }, clear=True), patch.object(worker_bridge.httpx, "AsyncClient", in_process_worker_client):
                    result = asyncio.run(worker_bridge.run_job(job_id, "apk.inspect", "uploads/sample.apk"))
            finally:
                worker_app.WORKSPACE_ROOT = original_root
                worker_app.WORKER_TOKEN = original_token

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["operation"], "apk.inspect")
        self.assertEqual(result["job_id"], job_id)
        self.assertTrue(result["apk"]["has_android_manifest"])
        self.assertEqual(result["artifact"]["sha256"], expected_sha256)



if __name__ == "__main__":
    unittest.main()
