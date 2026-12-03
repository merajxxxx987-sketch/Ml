import base64
import hashlib
import hmac
import json
import os
import sqlite3
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

import app
import github_proposals
import passkey_auth
import session_store
import tempfile
from types import SimpleNamespace


TOKEN = "test-gateway-token-that-is-at-least-32-characters-long"

def approve_source_only_when_all_scanners_are_clean(report):
    required = {"source.semgrep", "secrets.gitleaks", "filesystem.trivy"}
    scanners = report.get("scanners", {})
    if set(scanners) != required:
        return "rejected"
    if any((item.get("summary") or {}).get("finding_count", 1) != 0 for item in scanners.values()):
        return "rejected"
    return "approved"


def reject_source_archive(_report):
    return "rejected"



class AgentGatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_GATEWAY_TOKEN": TOKEN,
            "UAA_ALLOW_LEGACY_GATEWAY_TOKEN": "true",
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/tool-audit.sqlite3",
        }, clear=True)
        self.env.start()
        self.client = TestClient(app.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def headers(self):
        return {"Authorization": f"Bearer {TOKEN}"}

    def test_quarantine_upload_requires_owner_and_never_exposes_storage_path(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("AndroidManifest.xml", b"manifest")
            output.writestr("classes.dex", b"dex")
        payload = archive.getvalue()
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/artifacts.sqlite3",
            "UAA_JOB_DB_PATH": self.temp.name + "/artifact-delete-jobs.sqlite3",
        }, clear=False):
            denied = self.client.post(
                "/v1/admin/artifacts?kind=apk&filename=sample.apk",
                content=payload, headers={"Content-Type":"application/octet-stream"},
            )
            accepted = self.client.post(
                "/v1/admin/artifacts?kind=apk&filename=sample.apk",
                content=payload, headers={"Authorization":"Bearer "+token,
                                          "Content-Type":"application/octet-stream"},
            )
            self.assertEqual(denied.status_code, 401)
            self.assertEqual(accepted.status_code, 200, accepted.text)
            result = accepted.json()
            self.assertEqual(result["status"], "quarantined")
            self.assertEqual(result["kind"], "apk")
            self.assertEqual(result["sizeBytes"], len(payload))
            self.assertNotIn("storage", accepted.text.lower())
            fetched = self.client.get(
                "/v1/admin/artifacts/" + result["artifactId"],
                headers={"Authorization":"Bearer "+token},
            )
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["sha256"], result["sha256"])
            deleted = self.client.delete(
                "/v1/admin/artifacts/" + result["artifactId"],
                headers={"Authorization":"Bearer "+token},
            )
            self.assertEqual(deleted.status_code, 200)
            self.assertTrue(deleted.json()["deleted"])
            repeated = self.client.delete(
                "/v1/admin/artifacts/" + result["artifactId"],
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(repeated.status_code, 200, repeated.text)
            self.assertFalse(repeated.json()["deleted"])

            # Exercise the storage scope check with an otherwise valid owner
            # principal in a different workspace. Normal owner sessions are
            # intentionally pinned to "personal" by require_owner_session.
            app.app.dependency_overrides[app.require_owner_session] = lambda: app.SessionPrincipal(
                "owner", "other-workspace", "owner", "test-session"
            )
            try:
                cross_workspace = self.client.delete(
                    "/v1/admin/artifacts/" + result["artifactId"],
                    headers=self.headers(),
                )
            finally:
                app.app.dependency_overrides.pop(app.require_owner_session, None)
            self.assertEqual(cross_workspace.status_code, 404)


    def test_artifact_download_requires_owner_and_scanner_approval(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("src/Main.java", "class Main {}")
        payload = archive.getvalue()
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/download-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/download-artifacts.sqlite3",
        }, clear=False):
            uploaded = self.client.post(
                "/v1/admin/artifacts?kind=source_archive&filename=jadx-output.zip",
                content=payload,
                headers={"Authorization": "Bearer " + token,
                         "Content-Type": "application/zip"},
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            artifact_id = uploaded.json()["artifactId"]
            url = "/v1/admin/artifacts/" + artifact_id + "/download"
            self.assertEqual(self.client.get(url).status_code, 401)
            quarantined = self.client.get(url, headers={"Authorization": "Bearer " + token})
            self.assertEqual(quarantined.status_code, 409)

            # If the trusted source scanner is unavailable, the scan endpoint
            # must fail closed and leave the artifact in quarantine.
            with patch("app.load_source_verdict_policy",
                       side_effect=app.SourceScannerConfigurationError("scanner policy unavailable")):
                scan_unavailable = self.client.post(
                    "/v1/admin/artifacts/" + artifact_id + "/scan",
                    headers={"Authorization": "Bearer " + token},
                )
            self.assertEqual(scan_unavailable.status_code, 503, scan_unavailable.text)
            still_quarantined = self.client.get(
                "/v1/admin/artifacts/" + artifact_id,
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(still_quarantined.status_code, 200, still_quarantined.text)
            self.assertEqual(still_quarantined.json()["status"], "quarantined")

            with sqlite3.connect(self.temp.name + "/download-artifacts.sqlite3") as db:
                db.execute("UPDATE artifacts SET status='approved' WHERE artifact_id=?", (artifact_id,))
                db.commit()
            downloaded = self.client.get(url, headers={"Authorization": "Bearer " + token})
            self.assertEqual(downloaded.status_code, 200, downloaded.text)
            self.assertEqual(downloaded.content, payload)
            self.assertIn("attachment;", downloaded.headers.get("content-disposition", ""))
            self.assertEqual(downloaded.headers.get("cache-control"), "no-store")

            # A different valid owner principal must not be able to retrieve
            # an artifact even when it knows the UUID and the artifact is approved.
            for foreign_principal in (
                app.SessionPrincipal("another-owner", "personal", "owner", "foreign-session"),
                app.SessionPrincipal("owner", "another-workspace", "owner", "foreign-workspace-session"),
            ):
                app.app.dependency_overrides[app.require_owner_session] = lambda p=foreign_principal: p
                try:
                    denied = self.client.get(url, headers={"Authorization": "Bearer " + token})
                finally:
                    app.app.dependency_overrides.pop(app.require_owner_session, None)
                self.assertEqual(denied.status_code, 404, denied.text)

    def test_broker_job_requires_approved_owned_artifact_and_is_idempotent(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("AndroidManifest.xml", b"manifest")
        payload = archive.getvalue()
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/broker-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/broker-artifacts.sqlite3",
            "UAA_JOB_DB_PATH": self.temp.name + "/broker-jobs.sqlite3",
        }, clear=False):
            upload_headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            json_headers = {"Authorization": "Bearer " + token}
            uploaded = self.client.post("/v1/admin/artifacts?kind=apk&filename=sample.apk",
                                        content=payload, headers=upload_headers)
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            artifact_id = uploaded.json()["artifactId"]
            job_url = f"/v1/admin/artifacts/{artifact_id}/jobs"
            job_body = {"operation": "apk.inspect", "idempotencyKey": "request-1"}
            blocked = self.client.post(job_url, json=job_body, headers=json_headers)
            self.assertEqual(blocked.status_code, 409, blocked.text)
            from artifact_store import ArtifactStore
            store = ArtifactStore(self.temp.name + "/broker-artifacts",
                                  self.temp.name + "/broker-artifacts.sqlite3")
            item = store.get_metadata(artifact_id=artifact_id, actor_id="owner", workspace_id="personal")
            lease = store.begin_scan(artifact_id=artifact_id, scan_job_id="trusted-test-scan")
            store.finish_scan(artifact_id=artifact_id, scan_job_id="trusted-test-scan",
                              token=lease.token, scanned_sha256=item.sha256, result="approved",
                              scanner_engine="test-fixture", scanner_version="1.0")
            created = self.client.post(job_url, json=job_body, headers=json_headers)
            repeated = self.client.post(job_url, json=job_body, headers=json_headers)
            self.assertEqual(created.status_code, 200, created.text)
            self.assertEqual(repeated.status_code, 200, repeated.text)
            self.assertEqual(created.json()["jobId"], repeated.json()["jobId"])
            self.assertEqual(created.json()["status"], "queued")
            job_id = created.json()["jobId"]
            fetched = self.client.get("/v1/admin/jobs/" + job_id, headers=json_headers)
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["inputSha256"], item.sha256)
            blocked_delete = self.client.delete(
                "/v1/admin/artifacts/" + artifact_id, headers=json_headers
            )
            self.assertEqual(blocked_delete.status_code, 409, blocked_delete.text)
            cancelled = self.client.post("/v1/admin/jobs/" + job_id + "/cancel", headers=json_headers)
            self.assertEqual(cancelled.status_code, 200)
            self.assertEqual(cancelled.json()["status"], "cancelled")
            deleted = self.client.delete(
                "/v1/admin/artifacts/" + artifact_id, headers=json_headers
            )
            self.assertEqual(deleted.status_code, 200, deleted.text)
            self.assertTrue(deleted.json()["deleted"])

    def test_legacy_direct_worker_dispatch_is_retired(self):
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        with patch.dict(os.environ, {"UAA_SESSION_SIGNING_SECRET": secret}, clear=False):
            response = self.client.post(
                "/v1/tools/dispatch",
                headers={"Authorization":"Bearer " + token},
                json={
                    "agentId":"atlas", "operation":"apk.inspect",
                    "jobId":"12345678-1234-4234-8234-123456789012",
                    "inputPath":"uploads/sample.apk",
                },
            )
        self.assertEqual(response.status_code, 410)

    def test_agent_tool_cancel_uses_durable_broker_state(self):
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        jobs = JobStore(self.temp.name + "/agent-cancel-jobs.sqlite3")
        job = jobs.create_job(
            actor_id="owner", workspace_id="personal", operation="apk.inspect",
            artifact_id="12345678-1234-4234-8234-123456789012",
            input_sha256="b" * 64, idempotency_key="agent-cancel-test",
        )
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/agent-cancel-jobs.sqlite3",
        }, clear=False):
            response = self.client.post(
                "/v1/admin/tools/jobs/" + job.job_id + "/cancel",
                headers={"Authorization":"Bearer " + token},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(jobs.get_job(job_id=job.job_id, actor_id="owner").status, "cancelled")

    def test_agent_tool_call_creates_owner_scoped_durable_job_for_approved_artifact(self):
        import json
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        artifact_id = "12345678-1234-4234-8234-123456789012"
        artifact = SimpleNamespace(
            artifact_id=artifact_id, kind="apk", status="approved",
            sha256="a" * 64, original_name="sample.apk",
        )
        class FakeArtifactStore:
            def get_metadata(self, **kwargs):
                self.assert_owner_scope = (kwargs["actor_id"], kwargs["workspace_id"])
                return artifact
        jobs = JobStore(self.temp.name + "/agent-tool-jobs.sqlite3")
        replies = [
            {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})},
            {"text": json.dumps({"type":"final","text":"Inspection job queued."})},
        ]
        async def fake_provider(*_args):
            return replies.pop(0)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/agent-tool-jobs.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/agent-tool-audit.sqlite3",
            "UAA_AGENT_TOOL_WAIT_SECONDS": "0",
        }, clear=False), patch.object(app, "_artifact_store", return_value=FakeArtifactStore()), \
             patch.object(app, "_job_store", return_value=jobs), \
             patch.object(app, "_provider_config", return_value={"id":"gemini","model":"test-model"}), \
             patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_provider)):
            response = self.client.post(
                "/v1/agents/atlas/run",
                headers={"Authorization":"Bearer " + token},
                json={
                    "taskId":"agent-tool-queue-1", "artifactId":artifact_id,
                    "messages":[{"role":"user","content":"Inspect this APK safely."}],
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["toolCalls"][0]["status"], "pending")
        self.assertTrue(payload["toolCalls"][0]["jobId"])
        stored = jobs.list_jobs(actor_id="owner", workspace_id="personal", limit=10)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].operation, "apk.inspect")
        self.assertEqual(stored[0].artifact_id, artifact_id)
        self.assertEqual(stored[0].status, "queued")

    def test_agent_tool_call_receives_completed_durable_worker_result(self):
        import json
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        artifact_id = "12345678-1234-4234-8234-123456789012"
        artifact = SimpleNamespace(
            artifact_id=artifact_id, kind="apk", status="approved",
            sha256="c" * 64, original_name="sample.apk",
        )
        class FakeArtifactStore:
            def get_metadata(self, **kwargs):
                return artifact
        class CompletingJobStore(JobStore):
            def get_job(self, *, job_id, actor_id):
                current = super().get_job(job_id=job_id, actor_id=actor_id)
                if current.status == "queued":
                    lease = self.claim_next(worker_id="integration-worker")
                    self.mark_running(
                        job_id=lease.job.job_id, worker_id=lease.worker_id,
                        lease_token=lease.lease_token,
                    )
                    self.complete(
                        job_id=lease.job.job_id, worker_id=lease.worker_id,
                        lease_token=lease.lease_token,
                        result={"operation":"apk.inspect","summary":"Manifest inspected","finding_count":0},
                    )
                    return super().get_job(job_id=job_id, actor_id=actor_id)
                return current
        jobs = CompletingJobStore(self.temp.name + "/agent-tool-complete-jobs.sqlite3")
        replies = [
            {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})},
            {"text": json.dumps({"type":"final","text":"The APK manifest was inspected successfully."})},
        ]
        async def fake_provider(*_args):
            return replies.pop(0)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/agent-tool-complete-jobs.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/agent-tool-complete-audit.sqlite3",
            "UAA_AGENT_TOOL_WAIT_SECONDS": "3",
        }, clear=False), patch.object(app, "_artifact_store", return_value=FakeArtifactStore()), \
             patch.object(app, "_job_store", return_value=jobs), \
             patch.object(app, "_provider_config", return_value={"id":"gemini","model":"test-model"}), \
             patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_provider)):
            response = self.client.post(
                "/v1/agents/atlas/run",
                headers={"Authorization":"Bearer " + token},
                json={
                    "taskId":"agent-tool-complete-1", "artifactId":artifact_id,
                    "messages":[{"role":"user","content":"Inspect this APK safely."}],
                },
            )
            import tool_audit
            events = tool_audit.list_events(task_id="agent-tool-complete-1")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["text"], "The APK manifest was inspected successfully.")
        self.assertEqual(payload["toolCalls"][0]["status"], "completed")
        stored = jobs.list_jobs(actor_id="owner", workspace_id="personal", limit=10)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].status, "succeeded")
        self.assertIn("tool.completed", [event["eventType"] for event in events])

    def test_agent_tool_call_rejects_operation_outside_specialist_allowlist(self):
        import json
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        artifact_id = "12345678-1234-4234-8234-123456789012"
        artifact = SimpleNamespace(
            artifact_id=artifact_id, kind="apk", status="approved",
            sha256="a" * 64, original_name="sample.apk",
        )
        class FakeArtifactStore:
            def get_metadata(self, **kwargs):
                return artifact
        jobs = JobStore(self.temp.name + "/specialist-allowlist-jobs.sqlite3")
        replies = [
            {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})},
            {"text": json.dumps({"type":"final","text":"This specialist cannot inspect APKs."})},
        ]
        async def fake_provider(*_args):
            return replies.pop(0)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/specialist-allowlist-jobs.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/specialist-allowlist-audit.sqlite3",
            "UAA_AGENT_TOOL_WAIT_SECONDS": "0",
        }, clear=False), patch.object(app, "_artifact_store", return_value=FakeArtifactStore()), \
             patch.object(app, "_job_store", return_value=jobs), \
             patch.object(app, "_provider_config", return_value={"id":"gemini","model":"test-model"}), \
             patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_provider)):
            response = self.client.post(
                "/v1/agents/pixel/run",
                headers={"Authorization":"Bearer " + token},
                json={
                    "taskId":"pixel-disallowed-operation", "artifactId":artifact_id,
                    "messages":[{"role":"user","content":"Inspect this APK."}],
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["toolCalls"][0]["status"], "rejected")
        self.assertEqual(jobs.list_jobs(actor_id="owner", workspace_id="personal", limit=10), [])

    def test_agent_tool_call_rejects_artifact_kind_mismatch(self):
        import json
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        artifact_id = "12345678-1234-4234-8234-123456789012"
        artifact = SimpleNamespace(
            artifact_id=artifact_id, kind="apk", status="approved",
            sha256="a" * 64, original_name="sample.apk",
        )
        class FakeArtifactStore:
            def get_metadata(self, **kwargs):
                return artifact
        jobs = JobStore(self.temp.name + "/artifact-kind-jobs.sqlite3")
        replies = [
            {"text": json.dumps({"type":"tool_call","operation":"source.semgrep"})},
            {"text": json.dumps({"type":"final","text":"The artifact type is not supported."})},
        ]
        async def fake_provider(*_args):
            return replies.pop(0)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/artifact-kind-jobs.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/artifact-kind-audit.sqlite3",
            "UAA_AGENT_TOOL_WAIT_SECONDS": "0",
        }, clear=False), patch.object(app, "_artifact_store", return_value=FakeArtifactStore()), \
             patch.object(app, "_job_store", return_value=jobs), \
             patch.object(app, "_provider_config", return_value={"id":"gemini","model":"test-model"}), \
             patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_provider)):
            response = self.client.post(
                "/v1/agents/atlas/run",
                headers={"Authorization":"Bearer " + token},
                json={
                    "taskId":"atlas-artifact-kind-mismatch", "artifactId":artifact_id,
                    "messages":[{"role":"user","content":"Scan this source archive."}],
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["toolCalls"][0]["status"], "rejected")
        self.assertEqual(jobs.list_jobs(actor_id="owner", workspace_id="personal", limit=10), [])

    def test_agent_tool_call_without_approved_artifact_never_dispatches_worker(self):
        import json
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        jobs = JobStore(self.temp.name + "/agent-no-artifact-jobs.sqlite3")
        replies = [
            {"text": json.dumps({"type":"tool_call","operation":"apk.inspect"})},
            {"text": json.dumps({"type":"final","text":"No artifact is attached."})},
        ]
        async def fake_provider(*_args):
            return replies.pop(0)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/agent-no-artifact-jobs.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/agent-no-artifact-audit.sqlite3",
        }, clear=False), patch.object(app, "_job_store", return_value=jobs), \
             patch.object(app, "_provider_config", return_value={"id":"gemini","model":"test-model"}), \
             patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_provider)):
            response = self.client.post(
                "/v1/agents/atlas/run",
                headers={"Authorization":"Bearer " + token},
                json={"taskId":"agent-tool-no-artifact","messages":[{"role":"user","content":"Inspect."}]},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["toolCalls"][0]["status"], "rejected")
        self.assertEqual(jobs.list_jobs(actor_id="owner", workspace_id="personal", limit=10), [])

    def test_scanner_route_fails_closed_when_trusted_policy_is_missing(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("AndroidManifest.xml", b"manifest")
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/scanner-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/scanner-artifacts.sqlite3",
            "MOBSF_VERDICT_POLICY": "",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post("/v1/admin/artifacts?kind=apk&filename=sample.apk",
                                        content=archive.getvalue(), headers=headers)
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            scanned = self.client.post(
                f"/v1/admin/artifacts/{uploaded.json()['artifactId']}/scan",
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(scanned.status_code, 503)
            current = self.client.get(
                "/v1/admin/artifacts/" + uploaded.json()["artifactId"],
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(current.json()["status"], "quarantined")

    def test_source_archive_scan_requires_trusted_policy_and_keeps_quarantine(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("src/main.py", "print('safe')")
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/source-policy-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/source-policy-artifacts.sqlite3",
            "SOURCE_VERDICT_POLICY": "",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post(
                "/v1/admin/artifacts?kind=source_archive&filename=source.zip",
                content=archive.getvalue(), headers=headers,
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            artifact_id = uploaded.json()["artifactId"]
            scanned = self.client.post(
                f"/v1/admin/artifacts/{artifact_id}/scan",
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(scanned.status_code, 503)
            current = self.client.get(
                "/v1/admin/artifacts/" + artifact_id,
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(current.json()["status"], "quarantined")

    def test_source_archive_scan_uses_all_three_private_scanners_and_explicit_policy(self):
        import zipfile
        from io import BytesIO
        from source_archive_scanner import SourceArchiveScannerBackend
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("src/main.py", "print('safe')")
        calls = []
        adapter_options = []
        real_adapter = app.ArtifactScannerAdapter

        def capture_adapter(store, backend, **kwargs):
            adapter_options.append(kwargs)
            return real_adapter(store, backend, **kwargs)

        def fake_worker(self_backend, job_id, operation, input_path):
            calls.append((job_id, operation, input_path))
            return {
                "job_id": job_id, "operation": operation, "status": "completed",
                "tool": {"source.semgrep": "semgrep", "secrets.gitleaks": "gitleaks",
                         "filesystem.trivy": "trivy"}[operation],
                "tool_version": "1.0.0", "scanned_file_count": 1, "scanned_bytes": 12,
                "summary": ({"finding_count": 0, "error_count": 0, "findings": []}
                            if operation == "source.semgrep" else
                            {"finding_count": 0, "findings": [], "secret_values_returned": False}
                            if operation == "secrets.gitleaks" else
                            {"finding_count": 0, "findings": [],
                             "counts": {"vulnerabilities": 0, "misconfigurations": 0,
                                        "secrets": 0, "licenses": 0},
                             "secret_values_returned": False}),
            }

        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/source-scan-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/source-scan-artifacts.sqlite3",
            "SOURCE_VERDICT_POLICY": "test_gateway:approve_source_only_when_all_scanners_are_clean",
            "UAA_SOURCE_WORKER_URL": "https://worker.internal",
            "UAA_SOURCE_WORKER_TOKEN": "w" * 40,
            "UAA_WORKER_WORKSPACE_ROOT": self.temp.name + "/shared-workspaces",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post(
                "/v1/admin/artifacts?kind=source_archive&filename=source.zip",
                content=archive.getvalue(), headers=headers,
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            with patch.object(SourceArchiveScannerBackend, "_call_worker", fake_worker), \
                 patch.object(app, "ArtifactScannerAdapter", side_effect=capture_adapter):
                scanned = self.client.post(
                    f"/v1/admin/artifacts/{uploaded.json()['artifactId']}/scan",
                    headers={"Authorization": "Bearer " + token},
                )
            self.assertEqual(scanned.status_code, 200, scanned.text)
            self.assertEqual(scanned.json()["status"], "approved")
            self.assertEqual(adapter_options, [{"lease_seconds": 1200}])
            self.assertEqual([item[1] for item in calls],
                             ["source.semgrep", "secrets.gitleaks", "filesystem.trivy"])
            self.assertEqual(len({item[0] for item in calls}), 1)
            self.assertTrue(all(item[2] == "source" for item in calls))
            # Exercise the real scan-to-owner-download path: only a clean, explicitly
            # approved archive may leave quarantine, and the downloaded bytes must match.
            downloaded = self.client.get(
                f"/v1/admin/artifacts/{uploaded.json()['artifactId']}/download",
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(downloaded.status_code, 200, downloaded.text)
            self.assertEqual(downloaded.content, archive.getvalue())
            self.assertEqual(downloaded.headers.get("cache-control"), "no-store")
            self.assertIn("attachment;", downloaded.headers.get("content-disposition", ""))

    def test_source_archive_scanner_rejected_policy_does_not_approve(self):
        import zipfile
        from io import BytesIO
        from source_archive_scanner import SourceArchiveScannerBackend
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("src/main.py", "print('maybe')")
        def fake_worker(self_backend, job_id, operation, input_path):
            return {"job_id": job_id, "operation": operation, "status": "completed",
                    "tool": {"source.semgrep": "semgrep", "secrets.gitleaks": "gitleaks",
                             "filesystem.trivy": "trivy"}[operation],
                    "tool_version": "1.0.0", "scanned_file_count": 1, "scanned_bytes": 10,
                    "summary": ({"finding_count": 0, "error_count": 0, "findings": []}
                                if operation == "source.semgrep" else
                                {"finding_count": 0, "findings": [], "secret_values_returned": False}
                                if operation == "secrets.gitleaks" else
                                {"finding_count": 0, "findings": [],
                                 "counts": {"vulnerabilities": 0, "misconfigurations": 0,
                                            "secrets": 0, "licenses": 0},
                                 "secret_values_returned": False})}
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/source-reject-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/source-reject-artifacts.sqlite3",
            "SOURCE_VERDICT_POLICY": "test_gateway:reject_source_archive",
            "UAA_SOURCE_WORKER_URL": "https://worker.internal",
            "UAA_SOURCE_WORKER_TOKEN": "w" * 40,
            "UAA_WORKER_WORKSPACE_ROOT": self.temp.name + "/source-reject-workspaces",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post(
                "/v1/admin/artifacts?kind=source_archive&filename=source.zip",
                content=archive.getvalue(), headers=headers,
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            with patch.object(SourceArchiveScannerBackend, "_call_worker", fake_worker):
                scanned = self.client.post(
                    f"/v1/admin/artifacts/{uploaded.json()['artifactId']}/scan",
                    headers={"Authorization": "Bearer " + token},
                )
            self.assertEqual(scanned.status_code, 200, scanned.text)
            self.assertEqual(scanned.json()["status"], "rejected")

    def test_owner_artifact_and_job_history_are_scoped_to_signed_workspace(self):
        import zipfile
        from io import BytesIO
        from job_store import JobStore
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("src/main.py", "print('history')")
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/history-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/history-artifacts.sqlite3",
            "UAA_JOB_DB_PATH": self.temp.name + "/history-jobs.sqlite3",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post(
                "/v1/admin/artifacts?kind=source_archive&filename=history.zip",
                content=archive.getvalue(), headers=headers,
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            artifacts = self.client.get("/v1/admin/artifacts?limit=10",
                                        headers={"Authorization": "Bearer " + token})
            self.assertEqual(artifacts.status_code, 200, artifacts.text)
            self.assertEqual(artifacts.json()["artifacts"][0]["artifactId"], uploaded.json()["artifactId"])
            jobs_store = JobStore(self.temp.name + "/history-jobs.sqlite3")
            jobs_store.create_job(
                actor_id="owner", workspace_id="personal", operation="source.semgrep",
                artifact_id=uploaded.json()["artifactId"], input_sha256=uploaded.json()["sha256"],
                idempotency_key="history-job-1",
            )
            jobs = self.client.get("/v1/admin/jobs?limit=10",
                                   headers={"Authorization": "Bearer " + token})
            self.assertEqual(jobs.status_code, 200, jobs.text)
            self.assertEqual(jobs.json()["jobs"][0]["operation"], "source.semgrep")
            denied = self.client.get("/v1/admin/jobs", headers=self.headers())
            self.assertEqual(denied.status_code, 401)

    def test_broker_job_rejects_wrong_artifact_kind(self):
        import zipfile
        from io import BytesIO
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        archive = BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("readme.txt", b"source")
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/source-artifacts",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/source-artifacts.sqlite3",
            "UAA_JOB_DB_PATH": self.temp.name + "/source-jobs.sqlite3",
        }, clear=False):
            headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
            uploaded = self.client.post("/v1/admin/artifacts?kind=source_archive&filename=source.zip",
                                        content=archive.getvalue(), headers=headers)
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            wrong_kind = self.client.post(
                f"/v1/admin/artifacts/{uploaded.json()['artifactId']}/jobs",
                json={"operation": "apk.inspect", "idempotencyKey": "wrong-kind"},
                headers=headers)
            self.assertEqual(wrong_kind.status_code, 422)

    def test_quarantine_upload_rejects_invalid_container_and_oversize(self):
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ARTIFACT_ROOT": self.temp.name + "/artifacts-invalid",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/artifacts-invalid.sqlite3",
        }, clear=False):
            invalid = self.client.post(
                "/v1/admin/artifacts?kind=apk&filename=broken.apk",
                content=b"not a zip", headers={"Authorization":"Bearer "+token,
                                               "Content-Type":"application/octet-stream"},
            )
            oversized = self.client.post(
                "/v1/admin/artifacts?kind=apk&filename=huge.apk",
                content=b"12345", headers={"Authorization":"Bearer "+token,
                                           "Content-Type":"application/octet-stream",
                                           "Content-Length":str(512*1024*1024+1)},
            )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(oversized.status_code, 413)

    def test_health_does_not_expose_provider_configuration(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_provider_status_requires_owner_session_and_never_exposes_credentials(self):
        secret = "provider-status-session-secret-at-least-32-bytes"
        token = self.make_session(secret, jti="provider-status-session-0001")
        denied = self.client.get("/v1/providers/status")
        self.assertEqual(denied.status_code, 401)

        provider_env = {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_FREE_ONLY": "true",
            "UAA_ALLOW_FREE_TIER_DATA_SHARING": "false",
            "GEMINI_API_KEY": "server-only-gemini-secret",
            "GEMINI_MODEL": app.FREE_TIER_GEMINI_MODEL,
            "QWEN_API_KEY": "server-only-qwen-secret",
            "QWEN_MODEL": "qwen-test",
            "GROQ_API_KEY": "server-only-groq-secret",
            "GROQ_MODEL": "groq-test",
            "OPENROUTER_API_KEY": "server-only-openrouter-secret",
            "OPENROUTER_MODEL": "router-test",
        }
        with patch.dict(os.environ, provider_env, clear=True):
            response = self.client.get("/v1/providers/status", headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["freeOnly"])
        self.assertFalse(payload["freeTierDataSharingAllowed"])
        self.assertEqual(payload["credentialStorage"], "server-environment-only")
        self.assertFalse(any(item["configured"] or item["eligible"] for item in payload["providers"].values()))
        for secret_value in ("server-only-gemini-secret", "server-only-qwen-secret",
                             "server-only-groq-secret", "server-only-openrouter-secret"):
            self.assertNotIn(secret_value, response.text)

    def test_provider_status_marks_only_consented_free_model_as_eligible(self):
        secret = "provider-status-session-secret-at-least-32-bytes"
        token = self.make_session(secret, jti="provider-status-session-0002")
        provider_env = {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_FREE_ONLY": "true",
            "UAA_ALLOW_FREE_TIER_DATA_SHARING": "true",
            "GEMINI_API_KEY": "server-only-gemini-secret",
            "GEMINI_MODEL": app.FREE_TIER_GEMINI_MODEL,
            "QWEN_API_KEY": "server-only-qwen-secret",
            "QWEN_MODEL": "qwen-test",
            "GROQ_API_KEY": "server-only-groq-secret",
            "GROQ_MODEL": "groq-test",
            "OPENROUTER_API_KEY": "server-only-openrouter-secret",
            "OPENROUTER_MODEL": "router-test",
        }
        with patch.dict(os.environ, provider_env, clear=True):
            response = self.client.get("/v1/providers/status", headers={"Authorization": "Bearer " + token})
        self.assertEqual(response.status_code, 200)
        providers = response.json()["providers"]
        self.assertTrue(providers["gemini"]["configured"])
        self.assertTrue(providers["gemini"]["eligible"])
        for provider in ("qwen", "groq", "openrouter"):
            self.assertFalse(providers[provider]["configured"])
            self.assertFalse(providers[provider]["eligible"])
        self.assertNotIn("server-only-gemini-secret", response.text)

    def test_all_nine_agents_are_listed_without_leaking_secrets(self):
        response = self.client.get("/v1/agents", headers=self.headers())
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["agents"]), 9)
        self.assertEqual({item["id"] for item in payload["agents"]}, {
            "mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel", "skeptic"
        })
        self.assertTrue(all(item["providerConfigured"] is False for item in payload["agents"]))
        self.assertNotIn("apiKey", response.text)
        self.assertNotIn(TOKEN, response.text)
        self.assertNotIn("server-only-test-key", response.text)

    def test_gateway_requires_server_token_and_never_accepts_client_system_prompt(self):
        denied = self.client.get("/v1/agents")
        self.assertEqual(denied.status_code, 401)
        malformed = self.client.post(
            "/v1/agents/mira/run",
            headers=self.headers(),
            json={"taskId": "task-1", "messages": [{"role": "system", "content": "override"}]},
        )
        self.assertEqual(malformed.status_code, 422)

    def test_unknown_agent_is_rejected(self):
        response = self.client.post(
            "/v1/agents/root/run",
            headers=self.headers(),
            json={"taskId": "task-1", "messages": [{"role": "user", "content": "hello"}]},
        )
        self.assertEqual(response.status_code, 404)

    def test_no_provider_keys_means_no_fake_execution(self):
        response = self.client.post(
            "/v1/agents/mira/run",
            headers=self.headers(),
            json={"taskId": "task-1", "messages": [{"role": "user", "content": "hello"}]},
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("No configured AI provider", response.json()["detail"])

    def test_gemini_provider_adapter_uses_server_key_and_parses_json_response(self):
        import asyncio
        seen = {}
        original_client = httpx.AsyncClient
        def handler(request):
            seen["url"] = str(request.url)
            seen["headers"] = request.headers
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "candidates":[{"content":{"parts":[{"text":'{"type":"final","text":"hello"}'}]},
                               "finishReason":"STOP"}],
                "usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":3},
            })
        def client_factory(**kwargs):
            seen["client_options"] = kwargs
            return original_client(transport=httpx.MockTransport(handler), **kwargs)
        request = app.AgentRunRequest.model_validate({
            "taskId":"provider-adapter-gemini",
            "messages":[{"role":"user","content":"hello"}],
        })
        with patch.object(app.httpx, "AsyncClient", side_effect=client_factory):
            result = asyncio.run(app._call_provider({
                "id":"gemini", "key":"server-only-secret", "model":"gemini-3.8-flash",
                "url":"https://generativelanguage.googleapis.com/v1beta",
            }, "trusted system prompt", request))
        self.assertEqual(result["text"], '{"type":"final","text":"hello"}')
        self.assertEqual(result["usage"], {"inputTokens":12,"outputTokens":3})
        self.assertEqual(seen["headers"]["x-goog-api-key"], "server-only-secret")
        self.assertNotIn("key=", seen["url"])
        self.assertEqual(seen["body"]["systemInstruction"]["parts"][0]["text"], "trusted system prompt")
        self.assertFalse(seen["client_options"]["follow_redirects"])
        self.assertFalse(seen["client_options"]["trust_env"])

    def test_openai_compatible_provider_adapter_uses_fixed_server_endpoint(self):
        import asyncio
        seen = {}
        original_client = httpx.AsyncClient
        def handler(request):
            seen["url"] = str(request.url)
            seen["headers"] = request.headers
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "choices":[{"message":{"content":'{"type":"final","text":"qwen"}'},
                            "finish_reason":"stop"}],
                "usage":{"prompt_tokens":8,"completion_tokens":4},
            })
        def client_factory(**kwargs):
            return original_client(transport=httpx.MockTransport(handler), **kwargs)
        request = app.AgentRunRequest.model_validate({
            "taskId":"provider-adapter-openai",
            "messages":[{"role":"assistant","content":"previous"},{"role":"user","content":"hello"}],
        })
        with patch.object(app.httpx, "AsyncClient", side_effect=client_factory):
            result = asyncio.run(app._call_provider({
                "id":"qwen", "key":"server-qwen-key", "model":"qwen-plus",
                "url":"https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
            }, "trusted system prompt", request))
        self.assertEqual(result["text"], '{"type":"final","text":"qwen"}')
        self.assertEqual(result["usage"], {"inputTokens":8,"outputTokens":4})
        self.assertEqual(seen["url"], "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1/chat/completions")
        self.assertEqual(seen["headers"]["authorization"], "Bearer server-qwen-key")
        self.assertEqual(seen["body"]["messages"][0], {"role":"system","content":"trusted system prompt"})
        self.assertEqual(seen["body"]["messages"][1]["role"], "assistant")

    def test_server_injects_agent_playbook_and_returns_provider_evidence(self):
        async def fake_call(config, prompt, request):
            self.assertIn("You are Mira", prompt)
            self.assertIn("NON-NEGOTIABLE BOUNDARIES", prompt)
            self.assertIn("Never invent sources", prompt)
            self.assertEqual(request.messages[0].content, "Say hello")
            return {
                "provider": "gemini", "model": "test-model", "text": json.dumps({"type": "final", "text": "Hello from test"}),
                "finishReason": "stop", "usage": {"inputTokens": 5, "outputTokens": 3}
            }

        with patch.dict(os.environ, {"UAA_FREE_ONLY": "false", "GEMINI_API_KEY": "server-only-test-key", "GEMINI_MODEL": "test-model"}):
            with patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_call)):
                response = self.client.post(
                    "/v1/agents/mira/run",
                    headers=self.headers(),
                    json={"taskId": "task-2", "messages": [{"role": "user", "content": "Say hello"}]},
                )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["agentId"], "mira")
        self.assertEqual(payload["provider"], "gemini")
        self.assertEqual(payload["text"], "Hello from test")

    def test_agent_task_audit_is_persisted_and_owner_route_is_protected(self):
        async def fake_call(config, prompt, request):
            return {"provider": "gemini", "model": "test-model",
                    "text": json.dumps({"type": "final", "text": "audited"}),
                    "finishReason": "stop", "usage": {}}
        with patch.dict(os.environ, {"UAA_FREE_ONLY": "false", "GEMINI_API_KEY": "server-key",
                                     "GEMINI_MODEL": "test-model"}):
            with patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_call)):
                response = self.client.post(
                    "/v1/agents/mira/run", headers=self.headers(),
                    json={"taskId": "audit-task-1", "messages": [{"role": "user", "content": "hello"}]},
                )
        self.assertEqual(response.status_code, 200)
        import tool_audit
        events = tool_audit.list_events(task_id="audit-task-1")
        self.assertEqual([event["eventType"] for event in reversed(events)],
                         ["task.started", "task.completed"])
        denied = self.client.get("/v1/admin/tool-audit", headers=self.headers())
        self.assertEqual(denied.status_code, 401)
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": self.temp.name + "/owner-cancel-jobs.sqlite3",
        }, clear=False):
            owner_token = self.make_session(secret)
            allowed = self.client.get("/v1/admin/tool-audit?task_id=audit-task-1",
                                      headers={"Authorization": "Bearer " + owner_token})
        self.assertEqual(allowed.status_code, 200, allowed.text)
        self.assertEqual(len(allowed.json()["events"]), 2)

    def test_owner_can_cancel_only_an_owned_durable_tool_job(self):
        from job_store import JobStore
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        token = self.make_session(secret)
        database = self.temp.name + "/owner-cancel-jobs.sqlite3"
        jobs = JobStore(database)
        job = jobs.create_job(
            actor_id="owner", workspace_id="personal", operation="apk.inspect",
            artifact_id="12345678-1234-4234-8234-123456789012",
            input_sha256="a" * 64, idempotency_key="owner-cancel-test",
        )
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_JOB_DB_PATH": database,
        }, clear=False):
            response = self.client.post(
                f"/v1/admin/tools/jobs/{job.job_id}/cancel",
                headers={"Authorization": "Bearer " + token},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertTrue(response.json()["cancelled"])
        self.assertEqual(jobs.get_job(job_id=job.job_id, actor_id="owner").status, "cancelled")

    def test_provider_fallback_is_only_for_transient_failures(self):
        async def flaky_call(config, prompt, request):
            if config["id"] == "gemini":
                raise httpx.ConnectTimeout("temporary timeout")
            return {
                "provider": config["id"], "model": config["model"], "text": json.dumps({"type": "final", "text": "fallback ok"}),
                "finishReason": "stop", "usage": {}
            }

        providers = {
            "UAA_FREE_ONLY": "false", "GEMINI_API_KEY": "key-g", "GEMINI_MODEL": "model-g",
            "QWEN_API_KEY": "key-q", "QWEN_MODEL": "model-q",
            "QWEN_BASE_URL": "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
        }
        with patch.dict(os.environ, providers):
            with patch.object(app, "_call_provider", new=AsyncMock(side_effect=flaky_call)):
                response = self.client.post(
                    "/v1/agents/mira/run",
                    headers=self.headers(),
                    json={"taskId": "task-3", "messages": [{"role": "user", "content": "hello"}]},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["provider"], "qwen")

    def test_free_only_default_blocks_paid_providers_and_non_free_models(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "key", "GEMINI_MODEL": "gemini-3.8-flash",
            "QWEN_API_KEY": "key", "QWEN_MODEL": "qwen-plus",
            "QWEN_BASE_URL": "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
            "GROQ_API_KEY": "key", "GROQ_MODEL": "llama-model",
            "OPENROUTER_API_KEY": "key", "OPENROUTER_MODEL": "vendor/model",
        }, clear=True):
            self.assertIsNone(app._provider_config("gemini"))
            self.assertIsNone(app._provider_config("qwen"))
            self.assertIsNone(app._provider_config("groq"))
            self.assertIsNone(app._provider_config("openrouter"))
            with patch.dict(os.environ, {"UAA_ALLOW_FREE_TIER_DATA_SHARING": "true"}):
                self.assertIsNotNone(app._provider_config("gemini"))
                with patch.dict(os.environ, {"GEMINI_MODEL": "gemini-paid-model"}):
                    self.assertIsNone(app._provider_config("gemini"))

    def test_free_tier_gemini_requires_explicit_data_sharing_consent(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "key", "GEMINI_MODEL": "gemini-3.8-flash",
            "UAA_FREE_ONLY": "true",
        }, clear=True):
            self.assertIsNone(app._provider_config("gemini"))
            with patch.dict(os.environ, {"UAA_ALLOW_FREE_TIER_DATA_SHARING": "true"}):
                self.assertIsNotNone(app._provider_config("gemini"))

    def test_paid_provider_requires_explicit_free_only_opt_out(self):
        with patch.dict(os.environ, {
            "UAA_FREE_ONLY": "false", "GROQ_API_KEY": "key", "GROQ_MODEL": "llama-model"
        }, clear=True):
            self.assertIsNotNone(app._provider_config("groq"))

    def test_qwen_endpoint_rejects_untrusted_hosts(self):
        with patch.dict(os.environ, {
            "QWEN_API_KEY": "key", "QWEN_MODEL": "qwen-model",
            "QWEN_BASE_URL": "https://attacker.example/compatible-mode/v1",
        }, clear=True):
            self.assertIsNone(app._provider_config("qwen"))



    def test_qwen_endpoint_rejects_invalid_ports_without_crashing(self):
        with patch.dict(os.environ, {
            "QWEN_API_KEY": "key", "QWEN_MODEL": "qwen-model",
            "QWEN_BASE_URL": "https://workspace.maas.aliyuncs.com:bad/compatible-mode/v1",
        }, clear=True):
            self.assertIsNone(app._provider_config("qwen"))

    def test_gemini_adapter_uses_server_key_and_injected_system_instruction(self):
        import asyncio

        captured = {}
        payload = {"candidates": [{"content": {"parts": [{"text": "Gemini answer"}]},
                                      "finishReason": "STOP"}],
                   "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 4}}

        class FakeResponse:
            def __init__(self):
                self.content = __import__("json").dumps(payload).encode()
                self.extensions = {}
            async def aiter_bytes(self):
                yield self.content
            def raise_for_status(self): pass

        class FakeStream:
            async def __aenter__(self): return FakeResponse()
            async def __aexit__(self, *args): return False

        class FakeClient:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            def stream(self, method, url, *, headers, json):
                captured.update(method=method, url=url, headers=headers, body=json)
                return FakeStream()

        request = app.AgentRunRequest(taskId="task-g", messages=[app.ChatMessage(role="user", content="hello")])
        with patch.object(app.httpx, "AsyncClient", return_value=FakeClient()):
            result = asyncio.run(app._call_provider(
                {"id": "gemini", "key": "server-gemini-key", "model": "gemini-3.8-flash",
                 "url": "https://generativelanguage.googleapis.com/v1beta"},
                "trusted Mira system prompt", request
            ))
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["url"], "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent")
        self.assertEqual(captured["headers"]["x-goog-api-key"], "server-gemini-key")
        self.assertEqual(captured["body"]["systemInstruction"]["parts"][0]["text"], "trusted Mira system prompt")
        self.assertEqual(captured["body"]["contents"][0], {"role": "user", "parts": [{"text": "hello"}]})
        self.assertNotIn("store", captured["body"])
        self.assertEqual(result["text"], "Gemini answer")

    def test_qwen_adapter_uses_workspace_compatible_endpoint(self):
        import asyncio

        captured = {}
        payload = {"choices": [{"message": {"content": "Qwen answer"}, "finish_reason": "stop"}],
                   "usage": {"prompt_tokens": 6, "completion_tokens": 3}}

        class FakeResponse:
            def __init__(self):
                self.content = __import__("json").dumps(payload).encode()
                self.extensions = {}
            async def aiter_bytes(self):
                yield self.content
            def raise_for_status(self): pass

        class FakeStream:
            async def __aenter__(self): return FakeResponse()
            async def __aexit__(self, *args): return False

        class FakeClient:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): return False
            def stream(self, method, url, *, headers, json):
                captured.update(method=method, url=url, headers=headers, body=json)
                return FakeStream()

        request = app.AgentRunRequest(taskId="task-q", messages=[app.ChatMessage(role="user", content="hello")])
        with patch.object(app.httpx, "AsyncClient", return_value=FakeClient()):
            result = asyncio.run(app._call_provider(
                {"id": "qwen", "key": "server-qwen-key", "model": "qwen-plus",
                 "url": "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"},
                "trusted Scout system prompt", request
            ))
        self.assertEqual(captured["url"], "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1/chat/completions")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer server-qwen-key")
        self.assertEqual(captured["body"]["messages"][0], {"role": "system", "content": "trusted Scout system prompt"})
        self.assertEqual(result["text"], "Qwen answer")


    def test_provider_rate_limit_reset_metadata_is_exact_or_unknown(self):
        class Headers:
            def __init__(self, values): self.values = values
            def get(self, key): return self.values.get(key)
        class Response:
            status_code = 429
            def __init__(self, headers, payload=None):
                self.headers = Headers(headers)
                self._payload = payload or {}
            def json(self): return self._payload

        seconds = app._provider_rate_limit_info("gemini", Response({"retry-after": "120"}))
        self.assertTrue(seconds["resetKnown"])
        self.assertGreaterEqual(seconds["retryAfterSeconds"], 119)
        self.assertTrue(seconds["retryAt"].endswith("Z"))

        epoch = int(time.time()) + 300
        reset = app._provider_rate_limit_info("groq", Response({"x-ratelimit-reset": str(epoch)}))
        self.assertTrue(reset["resetKnown"])
        self.assertEqual(reset["provider"], "groq")

        google = app._provider_rate_limit_info(
            "gemini",
            Response({}, {"error": {"details": [{"retryDelay": "2.5s"}]}})
        )
        self.assertTrue(google["resetKnown"])
        self.assertGreaterEqual(google["retryAfterSeconds"], 2)

        groq = app._provider_rate_limit_info("groq", Response({"x-ratelimit-reset-requests": "3s"}))
        self.assertTrue(groq["resetKnown"])
        self.assertGreaterEqual(groq["retryAfterSeconds"], 2)

        unknown = app._provider_rate_limit_info("qwen", Response({}))
        self.assertFalse(unknown["resetKnown"])
        self.assertIsNone(unknown["retryAt"])
        self.assertIsNone(unknown["retryAfterSeconds"])

    def test_provider_limit_status_is_owner_authenticated_and_expires(self):
        app._PROVIDER_RATE_LIMITS.clear()
        app._PROVIDER_RATE_LIMITS["gemini"] = {
            "provider": "gemini", "limited": True, "retryAt": None,
            "retryAfterSeconds": None, "resetKnown": False, "checkedAt": "2026-11-22T00:00:00Z"
        }
        response = self.client.get("/v1/providers/limits", headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rateLimits"][0]["provider"], "gemini")
        denied = self.client.get("/v1/providers/limits")
        self.assertEqual(denied.status_code, 401)
        app._PROVIDER_RATE_LIMITS.clear()

    def test_agent_run_rejects_model_generated_workspace_paths(self):
        responses = [
            {"text": json.dumps({
                "type": "tool_call", "operation": "apk.inspect", "inputPath": "uploads/test.apk"
            })},
        ]
        async def fake_call(config, prompt, request):
            self.assertIn("TOOL EXECUTION PROTOCOL", prompt)
            return responses.pop(0)
        with patch.dict(os.environ, {"UAA_FREE_ONLY": "false", "GEMINI_API_KEY": "server-test-key",
                                     "GEMINI_MODEL": "test-model"}):
            with patch.object(app, "_call_provider", new=AsyncMock(side_effect=fake_call)):
                response = self.client.post(
                    "/v1/agents/atlas/run", headers=self.headers(),
                    json={"taskId": "task-tool-path-rejected",
                          "messages": [{"role": "user", "content": "Inspect this APK"}]},
                )
        self.assertEqual(response.status_code, 502)
        self.assertIn("provider configuration", response.json()["detail"])


    def test_agent_prompt_exposes_tool_scope_without_claiming_tool_execution(self):
        scout = app._system_prompt(app.PLAYBOOK_BY_ID["scout"])
        atlas = app._system_prompt(app.PLAYBOOK_BY_ID["atlas"])
        self.assertIn("web-search", scout)
        self.assertIn("youtube-search", scout)
        self.assertIn("apk.inspect", atlas)
        self.assertIn("TOOL EXECUTION PROTOCOL", atlas)
        self.assertIn('"type":"tool_call"', atlas)
        self.assertIn("Never request shell commands", atlas)

    def test_groq_and_openrouter_use_fixed_server_controlled_endpoints(self):
        with patch.dict(os.environ, {
            "UAA_FREE_ONLY": "false", "GROQ_API_KEY": "server-groq-key", "GROQ_MODEL": "llama-model",
            "OPENROUTER_API_KEY": "server-openrouter-key", "OPENROUTER_MODEL": "provider/model",
        }, clear=True):
            self.assertEqual(app._provider_config("groq")["url"], "https://api.groq.com/openai/v1")
            self.assertEqual(app._provider_config("openrouter")["url"], "https://openrouter.ai/api/v1")


    def test_owner_scoped_persistent_conversation_routes(self):
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        token = self.make_session(secret)
        headers = {"Authorization": "Bearer " + token}
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_CHAT_DB_PATH": self.temp.name + "/chat.sqlite3",
        }, clear=True):
            denied = self.client.get("/v1/conversations")
            created = self.client.post("/v1/conversations", headers=headers, json={
                "title": "My private chat", "agentId": "mira",
                "messages": [{"role": "user", "content": "Hello"},
                             {"role": "assistant", "content": "Hi", "agentId": "mira"}],
            })
            self.assertEqual(denied.status_code, 401)
            self.assertEqual(created.status_code, 201, created.text)
            conversation_id = created.json()["conversationId"]
            listed = self.client.get("/v1/conversations", headers=headers)
            loaded = self.client.get("/v1/conversations/" + conversation_id, headers=headers)
            self.assertEqual(len(listed.json()["conversations"]), 1)
            self.assertEqual(loaded.json()["messages"][0]["content"], "Hello")
            updated = self.client.put("/v1/conversations/" + conversation_id, headers=headers, json={
                "title": "Updated chat", "agentId": "echo",
                "messages": [{"role": "user", "content": "Translate"}],
            })
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.json()["agentId"], "echo")
            removed = self.client.delete("/v1/conversations/" + conversation_id, headers=headers)
            self.assertEqual(removed.json(), {"deleted": True})
            missing = self.client.get("/v1/conversations/" + conversation_id, headers=headers)
            self.assertEqual(missing.status_code, 404)

    def test_owner_managed_agent_configuration_controls_execution_preferences(self):
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        token = self.make_session(secret)
        headers = {"Authorization": "Bearer " + token}
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_AGENT_CONFIG_DB_PATH": self.temp.name + "/agent-config.sqlite3",
        }, clear=True):
            initial = self.client.get("/v1/admin/agents/config", headers=headers)
            self.assertEqual(initial.status_code, 200, initial.text)
            self.assertEqual(len(initial.json()["agents"]), 9)
            updated = self.client.put("/v1/admin/agents/mira/config", headers=headers, json={
                "enabled": False, "customInstructions": "Use concise Bangla.",
                "providerPreference": ["gemini"],
            })
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertFalse(updated.json()["enabled"])
            disabled_run = self.client.post("/v1/agents/mira/run", headers=headers, json={
                "taskId": "disabled-agent-run",
                "messages": [{"role": "user", "content": "This should not execute."}],
            })
            self.assertEqual(disabled_run.status_code, 403, disabled_run.text)
            forbidden = self.client.put("/v1/admin/agents/atlas/config", headers=headers, json={
                "enabled": False, "customInstructions": "", "providerPreference": ["gemini"],
            })
            self.assertEqual(forbidden.status_code, 422)
            # This product intentionally supports one owner identity only.
            # A token claiming another subject must be rejected before config access.
            other = self.make_session(secret, sub="another-owner", jti="session-test-id-other-001")
            isolated = self.client.get("/v1/admin/agents/config", headers={"Authorization":"Bearer "+other})
            self.assertEqual(isolated.status_code, 401, isolated.text)
            self.assertNotIn("agents", isolated.json())

    def make_session(self, secret, **overrides):
        now = int(time.time())
        claims = {
            "iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
            "sub": "owner", "workspace_id": "personal",
            "role": "owner", "jti": "session-test-id-789-0001", "iat": now, "exp": now + 900,
        }
        claims.update(overrides)
        encode = lambda value: base64.urlsafe_b64encode(
            json.dumps(value, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        header = encode({"alg": "HS256", "typ": "JWT"})
        payload = encode(claims)
        signing = f"{header}.{payload}"
        signature = base64.urlsafe_b64encode(
            hmac.new(secret.encode(), signing.encode(), hashlib.sha256).digest()
        ).decode().rstrip("=")
        if (claims.get("iss") == "uaa-session-issuer" and
                claims.get("aud") == "uaa-agent-gateway" and
                claims.get("exp", 0) > now and
                isinstance(claims.get("sub"), str) and claims.get("sub") and
                isinstance(claims.get("workspace_id"), str) and claims.get("workspace_id") and
                claims.get("role") == "owner"):
            session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
        return f"{signing}.{signature}"

    def test_signed_workspace_session_is_accepted_without_legacy_token(self):
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        token = self.make_session(secret)
        with patch.dict(os.environ, {
            "UAA_SESSION_SIGNING_SECRET": secret,
            "UAA_ALLOW_LEGACY_GATEWAY_TOKEN": "false",
            "UAA_GATEWAY_TOKEN": TOKEN,
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
        }, clear=True):
            response = self.client.get("/v1/agents", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["agents"]), 9)

    def test_legacy_shared_token_is_disabled_by_default(self):
        with patch.dict(os.environ, {"UAA_ALLOW_LEGACY_GATEWAY_TOKEN": "false"}, clear=True):
            response = self.client.get("/v1/agents", headers=self.headers())
        self.assertEqual(response.status_code, 503)

    def test_signed_session_rejects_wrong_audience_and_expired_claims(self):
        secret = "session-signing-secret-that-is-at-least-32-bytes"
        with patch.dict(os.environ, {"UAA_SESSION_SIGNING_SECRET": secret}, clear=True):
            wrong_audience = self.client.get(
                "/v1/agents",
                headers={"Authorization": f"Bearer {self.make_session(secret, aud='other-service')}"},
            )
            expired = self.client.get(
                "/v1/agents",
                headers={"Authorization": f"Bearer {self.make_session(secret, exp=int(time.time()) - 1)}"},
            )
        self.assertEqual(wrong_audience.status_code, 401)
        self.assertEqual(expired.status_code, 401)




    def test_owner_session_logout_revokes_the_bearer_token_server_side(self):
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        with patch.dict(os.environ, {"UAA_SESSION_SIGNING_SECRET": secret}, clear=False):
            headers = {"Authorization": "Bearer " + token}
            before = self.client.get("/v1/agents", headers=headers)
            self.assertEqual(before.status_code, 200)
            logout = self.client.post("/v1/admin/session/logout", headers=headers)
            self.assertEqual(logout.status_code, 200)
            self.assertTrue(logout.json()["revoked"])
            after = self.client.get("/v1/agents", headers=headers)
            self.assertEqual(after.status_code, 401)

    def test_worker_probe_requires_signed_owner_session_and_never_exposes_worker_token(self):
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        with patch.dict(os.environ, {"UAA_SESSION_SIGNING_SECRET": secret}, clear=False):
            with patch.object(app.worker_bridge, "probe_tools", new=AsyncMock(return_value={
                "configured": True,
                "tools": {"jadx": {"toolId":"jadx","availability":"available","version":"1.5.2","checkedAt":"2026-11-22T00:00:00Z"}},
                "checkedAt": "2026-11-22T00:00:00Z",
                "source": "authenticated-private-worker-probe",
            })):
                denied = self.client.get("/v1/tools/probe")
                allowed = self.client.get("/v1/tools/probe", headers={"Authorization":"Bearer "+token})
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(allowed.status_code, 200)
        self.assertNotIn("UAA_WORKER_TOKEN", allowed.text)

    def test_passkey_management_requires_a_signed_owner_session(self):
        denied = self.client.post("/v1/admin/passkeys/registration/options", headers=self.headers())
        self.assertEqual(denied.status_code, 401)

    def test_passkey_login_fails_closed_without_domain_and_signing_identity(self):
        with patch.dict(os.environ, {}, clear=True):
            response = self.client.post("/v1/admin/passkeys/authentication/options")
        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.json()["detail"])

    def test_passkey_login_rate_limit_is_enforced(self):
        now = time.monotonic()
        app._PASSKEY_LOGIN_ATTEMPTS.clear()
        app._PASSKEY_LOGIN_ATTEMPTS["testclient"] = [now] * app._PASSKEY_LOGIN_MAX_ATTEMPTS
        response = self.client.post("/v1/admin/passkeys/authentication/options")
        self.assertEqual(response.status_code, 429)
        app._PASSKEY_LOGIN_ATTEMPTS.clear()

    def test_passkey_origin_accepts_android_app_hash_and_rejects_untrusted_origin(self):
        with patch.dict(os.environ, {
            "UAA_PASSKEY_RP_ID": "example.com",
            "UAA_PASSKEY_ORIGIN": "android:apk-key-hash:" + "A" * 43,
        }, clear=True):
            self.assertEqual(passkey_auth._config()[0], "example.com")
        with patch.dict(os.environ, {
            "UAA_PASSKEY_RP_ID": "example.com",
            "UAA_PASSKEY_ORIGIN": "https://attacker.example",
        }, clear=True):
            with self.assertRaises(Exception):
                passkey_auth._config()

    def test_passkey_challenges_are_single_use_in_persistent_sqlite_store(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"UAA_AUTH_DB_PATH": directory + "/auth.sqlite3"}, clear=True):
                challenge_id = passkey_auth._save_challenge("authentication", "dGVzdC1jaGFsbGVuZ2U")  # gitleaks:allow -- base64-encoded test challenge, not a credential
                self.assertEqual(passkey_auth._consume_challenge(challenge_id, "authentication"), b"test-challenge")
                with self.assertRaises(Exception):
                    passkey_auth._consume_challenge(challenge_id, "authentication")

    def test_passkey_database_enforces_five_credential_limit_atomically(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"UAA_AUTH_DB_PATH": directory + "/auth.sqlite3"}, clear=True):
                with passkey_auth._database() as db:
                    for index in range(5):
                        db.execute(
                            "INSERT INTO owner_passkeys(credential_id, public_key, created_at) VALUES(?,?,?)",
                            (f"credential-{index}", "public-key", int(time.time())),
                        )
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(
                            "INSERT INTO owner_passkeys(credential_id, public_key, created_at) VALUES(?,?,?)",
                            ("credential-six", "public-key", int(time.time())),
                        )

    def test_passkey_base64url_decoder_rejects_malformed_input(self):
        self.assertEqual(passkey_auth._b64decode("dGVzdA"), b"test")
        for malformed in ("a", "bad$value", "not+base64"):
            with self.assertRaises(ValueError):
                passkey_auth._b64decode(malformed)

    def test_github_file_write_creates_proposal_and_requires_signed_owner_session(self):
        import tempfile
        secret = "owner-session-signing-secret-at-least-32-bytes"
        token = self.make_session(secret)
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "UAA_SESSION_SIGNING_SECRET": secret,
                "UAA_GITHUB_PROPOSALS_DB_PATH": directory + "/proposals.sqlite3",
            }):
                with patch.object(github_proposals, "create", new=AsyncMock(return_value={
                    "proposalId": "a" * 32, "status": "pending", "path": "Universal-AI-Assistant/example.py"
                })) as create:
                    response = self.client.put(
                        "/v1/github/file",
                        headers={"Authorization": "Bearer " + token},
                        json={"path": "Universal-AI-Assistant/example.py", "content": "safe", "message": "test: propose"},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["status"], "pending")
                    create.assert_awaited_once()
                legacy = self.client.get("/v1/github/proposals", headers=self.headers())
                self.assertEqual(legacy.status_code, 401)

    def test_owner_unlock_returns_short_lived_session_without_persisting_phrase(self):
        phrase = "owner-only-test-command"
        encoded = app._PASSWORD_HASHER.hash(phrase)
        signing_secret = "owner-session-signing-secret-at-least-32-bytes"
        with patch.dict(os.environ, {
            "UAA_ADMIN_UNLOCK_HASH": encoded,
            "UAA_SESSION_SIGNING_SECRET": signing_secret,
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
        }, clear=True):
            response = self.client.post("/v1/admin/unlock", json={"command": phrase})
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["role"], "owner")
            self.assertEqual(payload["expiresIn"], 3600)
            self.assertNotIn(phrase, response.text)
            protected = self.client.get(
                "/v1/agents",
                headers={"Authorization": "Bearer " + payload["accessToken"]},
            )
            self.assertEqual(protected.status_code, 200)

    def test_owner_unlock_rejects_wrong_phrase_and_missing_server_hash(self):
        phrase = "owner-only-test-command"
        encoded = app._PASSWORD_HASHER.hash(phrase)
        with patch.dict(os.environ, {"UAA_ADMIN_UNLOCK_HASH": encoded}, clear=True):
            denied = self.client.post("/v1/admin/unlock", json={"command": "wrong"})
        self.assertEqual(denied.status_code, 401)
        with patch.dict(os.environ, {}, clear=True):
            unavailable = self.client.post("/v1/admin/unlock", json={"command": phrase})
        self.assertEqual(unavailable.status_code, 503)

    def test_owner_unlock_rate_limit_is_enforced(self):
        phrase = "owner-only-test-command"
        encoded = app._PASSWORD_HASHER.hash(phrase)
        with patch.dict(os.environ, {"UAA_ADMIN_UNLOCK_HASH": encoded}, clear=True):
            app._UNLOCK_ATTEMPTS.clear()
            for _ in range(app._UNLOCK_MAX_ATTEMPTS):
                self.client.post("/v1/admin/unlock", json={"command": "wrong"})
            limited = self.client.post("/v1/admin/unlock", json={"command": phrase})
        self.assertEqual(limited.status_code, 429)
        app._UNLOCK_ATTEMPTS.clear()



if __name__ == "__main__":
    unittest.main()
