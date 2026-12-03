import base64
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import session_store


class ProjectWorkspaceRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/audit.sqlite3",
            "UAA_TEAM_RUN_DB_PATH": self.temp.name + "/team-runs.sqlite3",
            "UAA_PROJECT_DB_PATH": self.temp.name + "/projects.sqlite3",
            "UAA_PROJECT_ROOT": self.temp.name + "/project-files",
            "UAA_SESSION_SIGNING_SECRET": "project-route-test-secret-at-least-32-bytes",
        }, clear=False)
        self.env.start()
        self.client = TestClient(app.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def owner_token(self, subject="owner", workspace="personal", jti="project-route-session-0001"):
        now = int(time.time())
        claims = {"iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
                  "sub": subject, "workspace_id": workspace, "role": "owner",
                  "jti": jti, "iat": now, "exp": now + 900}
        encode = lambda value: base64.urlsafe_b64encode(
            json.dumps(value, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        signing = encode({"alg": "HS256", "typ": "JWT"}) + "." + encode(claims)
        signature = base64.urlsafe_b64encode(hmac.new(
            b"project-route-test-secret-at-least-32-bytes", signing.encode(), hashlib.sha256
        ).digest()).decode().rstrip("=")
        session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
        return signing + "." + signature

    def test_project_routes_require_signed_owner_session(self):
        self.assertEqual(self.client.get("/v1/projects/templates").status_code, 401)
        self.assertEqual(self.client.get("/v1/projects").status_code, 401)
        self.assertEqual(self.client.post("/v1/projects", json={
            "name": "No Auth", "templateId": "python-cli"
        }).status_code, 401)

    def test_owner_can_create_list_read_and_delete_project(self):
        headers = {"Authorization": "Bearer " + self.owner_token()}
        templates = self.client.get("/v1/projects/templates", headers=headers)
        self.assertEqual(templates.status_code, 200)
        self.assertEqual(len(templates.json()["templates"]), 3)
        created = self.client.post("/v1/projects", headers=headers, json={
            "name": "Mobile Tools", "templateId": "android-kotlin"
        })
        self.assertEqual(created.status_code, 201, created.text)
        project_id = created.json()["projectId"]
        self.assertEqual(created.json()["fileCount"], 2)
        self.assertEqual(self.client.get("/v1/projects", headers=headers).json()["projects"][0]["projectId"], project_id)
        self.assertEqual(self.client.get("/v1/projects/" + project_id, headers=headers).status_code, 200)
        deleted = self.client.delete("/v1/projects/" + project_id, headers=headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(self.client.get("/v1/projects/" + project_id, headers=headers).status_code, 404)

    def test_owner_can_list_and_read_project_source_files(self):
        headers = {"Authorization": "Bearer " + self.owner_token()}
        created = self.client.post("/v1/projects", headers=headers, json={
            "name": "Browse Source", "templateId": "python-cli"
        }).json()
        project_id = created["projectId"]
        listing = self.client.get(f"/v1/projects/{project_id}/files", headers=headers)
        self.assertEqual(listing.status_code, 200, listing.text)
        self.assertIn("main.py", {item["path"] for item in listing.json()["files"]})
        source = self.client.get(f"/v1/projects/{project_id}/files/main.py", headers=headers)
        self.assertEqual(source.status_code, 200, source.text)
        self.assertIn("Hello from your UAA project", source.json()["content"])
        traversal = self.client.get(f"/v1/projects/{project_id}/files/../outside", headers=headers)
        self.assertIn(traversal.status_code, (404, 400))
        other = {"Authorization": "Bearer " + self.owner_token("other", "personal", "project-file-other")}
        self.assertEqual(self.client.get(f"/v1/projects/{project_id}/files", headers=other).status_code, 401)

    def test_project_create_rejects_unreviewed_template_and_extra_fields(self):
        headers = {"Authorization": "Bearer " + self.owner_token()}
        bad_template = self.client.post("/v1/projects", headers=headers, json={
            "name": "Bad Template", "templateId": "../escape"
        })
        self.assertEqual(bad_template.status_code, 422)
        extra = self.client.post("/v1/projects", headers=headers, json={
            "name": "Bad Payload", "templateId": "python-cli", "path": "/tmp"
        })
        self.assertEqual(extra.status_code, 422)

    def test_projects_are_not_visible_across_owner_or_workspace(self):
        owner = {"Authorization": "Bearer " + self.owner_token()}
        other = {"Authorization": "Bearer " + self.owner_token("other", "personal", "project-route-other")}
        created = self.client.post("/v1/projects", headers=owner, json={
            "name": "Private Project", "templateId": "python-cli"
        }).json()
        project_id = created["projectId"]
        self.assertEqual(self.client.get("/v1/projects/" + project_id, headers=other).status_code, 401)
        self.assertEqual(self.client.delete("/v1/projects/" + project_id, headers=other).status_code, 401)


    def test_project_edit_requires_owner_preview_and_explicit_approval(self):
        headers = {"Authorization": "Bearer " + self.owner_token()}
        created = self.client.post("/v1/projects", headers=headers, json={
            "name": "Proposal Project", "templateId": "python-cli"
        }).json()
        project_id = created["projectId"]
        original = self.client.get(
            f"/v1/projects/{project_id}/files/main.py", headers=headers
        ).json()["content"]
        proposed = original + "\\n# owner approved change\\n"
        pending = self.client.post(
            f"/v1/projects/{project_id}/proposals", headers=headers,
            json={"path": "main.py", "content": proposed},
        )
        self.assertEqual(pending.status_code, 201, pending.text)
        proposal = pending.json()
        self.assertEqual(proposal["status"], "pending")
        self.assertEqual(proposal["preview"], proposed)
        detail = self.client.get(
            f"/v1/projects/{project_id}/proposals/{proposal['proposalId']}", headers=headers
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["preview"], proposed)
        unchanged = self.client.get(
            f"/v1/projects/{project_id}/files/main.py", headers=headers
        ).json()["content"]
        self.assertEqual(unchanged, original)
        listed = self.client.get(
            f"/v1/projects/{project_id}/proposals", headers=headers
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["proposals"][0]["proposalId"], proposal["proposalId"])
        approved = self.client.post(
            f"/v1/projects/{project_id}/proposals/{proposal['proposalId']}/approve",
            headers=headers,
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], "approved")
        updated = self.client.get(
            f"/v1/projects/{project_id}/files/main.py", headers=headers
        ).json()["content"]
        self.assertEqual(updated, proposed)
        repeated = self.client.post(
            f"/v1/projects/{project_id}/proposals/{proposal['proposalId']}/approve",
            headers=headers,
        )
        self.assertEqual(repeated.status_code, 409)

    def test_project_edit_proposals_are_owner_scoped_and_paths_bounded(self):
        headers = {"Authorization": "Bearer " + self.owner_token()}
        created = self.client.post("/v1/projects", headers=headers, json={
            "name": "Scoped Proposal", "templateId": "python-cli"
        }).json()
        project_id = created["projectId"]
        invalid = self.client.post(
            f"/v1/projects/{project_id}/proposals", headers=headers,
            json={"path": "../outside", "content": "unsafe"},
        )
        self.assertEqual(invalid.status_code, 404)
        proposal = self.client.post(
            f"/v1/projects/{project_id}/proposals", headers=headers,
            json={"path": "main.py", "content": "print('pending')\\n"},
        ).json()
        other = {"Authorization": "Bearer " + self.owner_token("other", "personal", "project-proposal-other")}
        denied = self.client.post(
            f"/v1/projects/{project_id}/proposals/{proposal['proposalId']}/approve",
            headers=other,
        )
        self.assertEqual(denied.status_code, 401)


if __name__ == "__main__":
    unittest.main()
