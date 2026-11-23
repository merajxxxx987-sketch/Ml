import base64
import hashlib
import hmac
import json
import os
import time
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app
import session_store


class AgentTeamRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_SESSION_DB_PATH": self.temp.name + "/sessions.sqlite3",
            "UAA_TOOL_AUDIT_DB_PATH": self.temp.name + "/audit.sqlite3",
            "UAA_SESSION_SIGNING_SECRET": "team-route-test-secret-at-least-32-bytes",
        }, clear=False)
        self.env.start()
        self.client = TestClient(app.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def owner_token(self):
        now = int(time.time())
        claims = {
            "iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
            "sub": "owner", "workspace_id": "personal", "role": "owner",
            "jti": "team-route-session-0001", "iat": now, "exp": now + 900,
        }
        encode = lambda value: base64.urlsafe_b64encode(
            json.dumps(value, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        signing = encode({"alg": "HS256", "typ": "JWT"}) + "." + encode(claims)
        signature = base64.urlsafe_b64encode(hmac.new(
            b"team-route-test-secret-at-least-32-bytes", signing.encode(), hashlib.sha256
        ).digest()).decode().rstrip("=")
        session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
        return signing + "." + signature

    def test_team_route_requires_signed_owner_session(self):
        response = self.client.post("/v1/teams/run", json={
            "goal": "coordinate", "tasks": [{
                "id": "research", "title": "Research", "description": "Find facts",
                "assignedTo": "scout"
            }]
        })
        self.assertEqual(response.status_code, 401)

    def test_team_route_hands_off_results_and_invokes_independent_reviewer(self):
        async def fake_run(agent_id, request, principal):
            if agent_id == "skeptic":
                return {"text": json.dumps({
                    "type": "final",
                    "text": json.dumps({"approved": True, "summary": "Independent review passed.", "findings": []})
                })}
            return {"text": f"Finding by {agent_id}", "provider": "gemini", "finishReason": "stop", "toolCalls": []}

        token = self.owner_token()
        with patch.object(app, "_run_agent", new=AsyncMock(side_effect=fake_run)) as runner:
            response = self.client.post("/v1/teams/run", headers={
                "Authorization": "Bearer " + token
            }, json={
                "goal": "Research and verify a question",
                "tasks": [
                    {"id": "research", "title": "Research", "description": "Gather evidence", "assignedTo": "scout"},
                    {"id": "verify", "title": "Verify", "description": "Check evidence", "assignedTo": "verity", "dependsOn": ["research"]}
                ]
            })
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["completed"], 2)
        self.assertEqual(payload["reviewStatus"], "passed")
        self.assertEqual(payload["review"]["agentId"], "skeptic")
        self.assertEqual(runner.await_count, 3)

    def test_team_route_rejects_cycles_and_skeptic_assignment(self):
        token = self.owner_token()
        headers = {"Authorization": "Bearer " + token}
        cycle = self.client.post("/v1/teams/run", headers=headers, json={
            "goal": "bad plan",
            "tasks": [
                {"id": "a", "title": "A", "description": "A", "assignedTo": "scout", "dependsOn": ["b"]},
                {"id": "b", "title": "B", "description": "B", "assignedTo": "verity", "dependsOn": ["a"]}
            ]
        })
        self.assertEqual(cycle.status_code, 422)
        skeptic = self.client.post("/v1/teams/run", headers=headers, json={
            "goal": "bad review",
            "tasks": [{"id": "a", "title": "A", "description": "A", "assignedTo": "skeptic"}]
        })
        self.assertEqual(skeptic.status_code, 422)


if __name__ == "__main__":
    unittest.main()
