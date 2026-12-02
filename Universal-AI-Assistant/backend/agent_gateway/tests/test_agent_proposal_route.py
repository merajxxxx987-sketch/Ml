from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app
import session_store


class AgentProposalRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/audit.sqlite3",
            "UAA_SESSION_SIGNING_SECRET": "proposal-route-test-secret-at-least-32-bytes",
        }, clear=False)
        self.env.start()
        self.client = TestClient(app.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def owner_token(self):
        now = int(time.time())
        claims = {
            "iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
            "sub": "owner", "workspace_id": "personal", "role": "owner",
            "jti": "proposal-route-session-" + __import__("uuid").uuid4().hex, "iat": now, "exp": now + 900,
        }
        encode = lambda value: base64.urlsafe_b64encode(
            json.dumps(value, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        signing = encode({"alg": "HS256", "typ": "JWT"}) + "." + encode(claims)
        signature = base64.urlsafe_b64encode(hmac.new(
            b"proposal-route-test-secret-at-least-32-bytes",
            signing.encode(), hashlib.sha256
        ).digest()).decode().rstrip("=")
        session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
        return signing + "." + signature

    def payload(self, **overrides):
        value = {
            "taskId": "proposal-route-test-1",
            "path": "Universal-AI-Assistant/apps/mobile/example.ts",
            "goal": "Add a small, tested helper.",
        }
        value.update(overrides)
        return value

    def post(self, agent="atlas", token=None, payload=None):
        headers = {"Authorization": "Bearer " + (token or self.owner_token())}
        return self.client.post(
            f"/v1/agents/{agent}/propose", headers=headers,
            json=payload or self.payload(),
        )

    def test_proposal_route_requires_signed_owner_session(self):
        response = self.client.post(
            "/v1/agents/atlas/propose", json=self.payload()
        )
        self.assertEqual(response.status_code, 401)

    def test_only_engineering_agents_can_create_proposals(self):
        for agent in ("mira", "scout", "echo", "verity", "pixel", "skeptic", "unknown"):
            with self.subTest(agent=agent):
                response = self.post(agent=agent)
                self.assertEqual(response.status_code, 403)

    def test_valid_proposal_is_saved_pending_and_never_auto_approved(self):
        proposal = {
            "proposalId": "proposal-123", "path": self.payload()["path"],
            "message": "feat: add helper", "status": "pending",
        }
        model_output = {
            "path": self.payload()["path"],
            "content": "export const helper = () => true;\n",
            "message": "feat: add helper",
        }
        with patch.object(app.github_bridge, "read_file", new=AsyncMock(return_value={
            "content": "export const oldValue = false;\n", "sha": "base-blob"
        })), patch.object(app, "_run_agent", new=AsyncMock(return_value={
            "text": json.dumps(model_output), "finishReason": "stop"
        })) as run_agent, patch.object(
            app.github_proposals, "create", new=AsyncMock(return_value=proposal)
        ) as create:
            response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["proposal"]["status"], "pending")
        self.assertTrue(response.json()["requiresOwnerApproval"])
        create.assert_awaited_once_with(
            self.payload()["path"], model_output["content"], model_output["message"]
        )
        self.assertEqual(run_agent.await_args.args[0], "atlas")

    def test_model_cannot_change_the_requested_path(self):
        model_output = {
            "path": "Universal-AI-Assistant/README.md",
            "content": "safe text", "message": "docs: update",
        }
        with patch.object(app.github_bridge, "read_file", new=AsyncMock(return_value={
            "content": "", "sha": None
        })), patch.object(app, "_run_agent", new=AsyncMock(return_value={
            "text": json.dumps(model_output), "finishReason": "stop"
        })), patch.object(app.github_proposals, "create", new=AsyncMock()) as create:
            response = self.post()
        self.assertEqual(response.status_code, 422)
        create.assert_not_awaited()

    def test_incomplete_or_invalid_model_output_never_creates_proposal(self):
        for output, finish in (("not-json", "stop"), (json.dumps({
            "path": self.payload()["path"], "content": "x", "message": "ok", "extra": True
        }), "stop"), (json.dumps({
            "path": self.payload()["path"], "content": "x", "message": "ok"
        }), "tool_pending")):
            with self.subTest(finish=finish, output=output[:20]):
                with patch.object(app.github_bridge, "read_file", new=AsyncMock(return_value={
                    "content": "", "sha": None
                })), patch.object(app, "_run_agent", new=AsyncMock(return_value={
                    "text": output, "finishReason": finish
                })), patch.object(app.github_proposals, "create", new=AsyncMock()) as create:
                    response = self.post()
                self.assertIn(response.status_code, (422, 502))
                create.assert_not_awaited()

    def test_proposal_path_validation_rejects_escape_attempt(self):
        response = self.post(payload=self.payload(path="../../README.md"))
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
