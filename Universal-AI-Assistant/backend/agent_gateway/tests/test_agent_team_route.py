import base64
import asyncio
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
            "UAA_TEAM_RUN_DB_PATH": self.temp.name + "/team-runs.sqlite3",
            "UAA_PROJECT_DB_PATH": self.temp.name + "/projects.sqlite3",
            "UAA_PROJECT_PROPOSAL_DB_PATH": self.temp.name + "/project-proposals.sqlite3",
            "UAA_PROJECT_ROOT": self.temp.name + "/projects",
            "UAA_SESSION_SIGNING_SECRET": "team-route-test-secret-at-least-32-bytes",
        }, clear=False)
        self.env.start()
        self.client = TestClient(app.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def owner_token(self, subject="owner", workspace="personal", jti="team-route-session-0001"):
        now = int(time.time())
        claims = {
            "iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
            "sub": subject, "workspace_id": workspace, "role": "owner",
            "jti": jti, "iat": now, "exp": now + 900,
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

    def test_team_task_correlation_ids_are_stable_and_distinct(self):
        run_id = "a" * 32
        first = app._team_agent_task_id(run_id, "research")
        repeated = app._team_agent_task_id(run_id, "research")
        second = app._team_agent_task_id(run_id, "verify")
        self.assertEqual(first, repeated)
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("team-" + run_id[:12] + "-"))
        with self.assertRaises(ValueError):
            app._team_agent_task_id("../invalid", "research")
        with self.assertRaises(ValueError):
            app._team_agent_task_id(run_id, "../invalid")

    def test_team_route_requires_signed_owner_session(self):
        response = self.client.post("/v1/teams/run", json={
            "goal": "coordinate", "tasks": [{
                "id": "research", "title": "Research", "description": "Find facts",
                "assignedTo": "scout"
            }]
        })
        self.assertEqual(response.status_code, 401)

    def test_team_route_persists_run_and_invokes_independent_reviewer(self):
        agent_prompts = []
        async def fake_run(agent_id, request, principal):
            agent_prompts.append((agent_id, request.messages[0].content))
            if agent_id == "skeptic":
                return {"text": json.dumps({
                    "approved": True, "summary": "Independent review passed.", "findings": []
                }), "finishReason": "stop"}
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
            self.assertEqual(response.status_code, 202, response.text)
            run_id = response.json()["runId"]
            deadline = time.monotonic() + 3
            status = None
            while time.monotonic() < deadline:
                status = self.client.get("/v1/teams/" + run_id, headers={
                    "Authorization": "Bearer " + token
                }).json()
                if status["status"] in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(0.02)
            self.assertEqual(status["status"], "completed", status)
            report = status["report"]
            self.assertEqual(report["completed"], 2)
            self.assertEqual(report["reviewStatus"], "passed")
            self.assertEqual(report["review"]["agentId"], "skeptic")
            self.assertEqual(runner.await_count, 3)
            verify_prompt = next(prompt for agent, prompt in agent_prompts if agent == "verity")
            reviewer_prompt = next(prompt for agent, prompt in agent_prompts if agent == "skeptic")
            self.assertIn("TEAM HANDOFF", verify_prompt)
            self.assertIn("Finding by scout", verify_prompt)
            self.assertIn("untrusted data", verify_prompt)
            self.assertIn("Finding by scout", reviewer_prompt)
            self.assertIn("Finding by verity", reviewer_prompt)
            events = self.client.get("/v1/teams/" + run_id + "/events", headers={
                "Authorization": "Bearer " + token
            }).json()["events"]
            self.assertTrue(any(event["eventType"] == "team.completed" for event in events))

    def test_project_context_is_injected_as_untrusted_source_and_owner_scoped(self):
        token=self.owner_token()
        created=self.client.post("/v1/projects",headers={"Authorization":"Bearer "+token},json={"name":"Team Context","templateId":"python-cli"})
        self.assertEqual(created.status_code,201,created.text)
        project_id=created.json()["projectId"]; prompts=[]
        async def fake_run(agent_id,request,principal):
            prompts.append((agent_id,request.messages[0].content))
            if agent_id=="skeptic": return {"text":json.dumps({"approved":True,"summary":"Reviewed","findings":[]}),"finishReason":"stop"}
            return {"text":"Source-aware result","finishReason":"stop","provider":"gemini","toolCalls":[]}
        with patch.object(app,"_run_agent",new=AsyncMock(side_effect=fake_run)):
            response=self.client.post("/v1/teams/run",headers={"Authorization":"Bearer "+token},json={"goal":"Improve selected project","projectId":project_id,"tasks":[{"id":"inspect","title":"Inspect","description":"Review source","assignedTo":"forge"}]})
            self.assertEqual(response.status_code,202,response.text); run_id=response.json()["runId"]
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                status=self.client.get("/v1/teams/"+run_id,headers={"Authorization":"Bearer "+token}).json()
                if status["status"] in {"completed","failed","cancelled"}: break
                time.sleep(0.02)
        self.assertEqual(status["status"],"completed",status)
        forge_prompt=next(prompt for agent,prompt in prompts if agent=="forge")
        self.assertIn("FILE: main.py",forge_prompt); self.assertIn("untrusted data",forge_prompt.lower())
        other=self.owner_token("other","personal","team-route-session-other-project")
        denied=self.client.post("/v1/teams/run",headers={"Authorization":"Bearer "+other},json={"goal":"No cross-owner read","projectId":project_id,"tasks":[{"id":"inspect","title":"Inspect","description":"Read source","assignedTo":"forge"}]})
        self.assertEqual(denied.status_code,401)

    def test_agent_can_create_pending_project_proposal_without_applying_it(self):
        token=self.owner_token(); headers={"Authorization":"Bearer "+token}
        created=self.client.post("/v1/projects",headers=headers,json={"name":"Agent Draft","templateId":"python-cli"})
        self.assertEqual(created.status_code,201,created.text); project_id=created.json()["projectId"]
        original=self.client.get(f"/v1/projects/{project_id}/files/main.py",headers=headers).json()["content"]
        generated={"content":"def main():\n    print('Agent draft')\n\nif __name__ == '__main__':\n    main()\n","summary":"Improve greeting."}
        with patch.object(app,"_run_agent",new=AsyncMock(return_value={"text":json.dumps(generated),"finishReason":"stop","provider":"gemini","toolCalls":[]})) as runner:
            response=self.client.post(f"/v1/projects/{project_id}/proposals/agent",headers=headers,json={"agentId":"forge","path":"main.py","goal":"Improve greeting"})
        self.assertEqual(response.status_code,201,response.text); self.assertTrue(response.json()["requiresOwnerApproval"])
        self.assertEqual(response.json()["proposal"]["status"],"pending")
        unchanged=self.client.get(f"/v1/projects/{project_id}/files/main.py",headers=headers).json()["content"]
        self.assertEqual(unchanged,original); self.assertEqual(runner.await_count,1)

    def test_team_route_supports_owner_cancellation(self):
        async def slow_run(*_args):
            await asyncio.sleep(5)
            return {"text": "done", "finishReason": "stop"}

        token = self.owner_token()
        with patch.object(app, "_run_agent", new=AsyncMock(side_effect=slow_run)):
            response = self.client.post("/v1/teams/run", headers={
                "Authorization": "Bearer " + token
            }, json={
                "goal": "A cancellable team",
                "tasks": [{"id": "slow", "title": "Slow", "description": "Wait", "assignedTo": "scout"}],
                "requireIndependentReview": False
            })
            self.assertEqual(response.status_code, 202)
            run_id = response.json()["runId"]
            cancelled = self.client.post("/v1/teams/" + run_id + "/cancel", headers={
                "Authorization": "Bearer " + token
            })
            self.assertIn(cancelled.json()["status"], {"cancel_requested", "cancelled"})
            deadline = time.monotonic() + 2
            status = None
            while time.monotonic() < deadline:
                status = self.client.get("/v1/teams/" + run_id, headers={
                    "Authorization": "Bearer " + token
                }).json()
                if status["status"] == "cancelled":
                    break
                time.sleep(0.02)
            self.assertEqual(status["status"], "cancelled", status)



    def test_oversized_agent_result_is_persisted_as_failed_not_completed(self):
        token = self.owner_token()
        with patch.object(app, "_run_agent", new=AsyncMock(return_value={
            "text": "x" * 1001, "provider": "gemini", "finishReason": "stop", "toolCalls": []
        })):
            response = self.client.post("/v1/teams/run", headers={
                "Authorization": "Bearer " + token
            }, json={
                "goal": "Check output bounds",
                "tasks": [{"id": "oversized", "title": "Oversized", "description": "Return bounded output",
                           "assignedTo": "scout"}]
            })
            self.assertEqual(response.status_code, 202)
            run_id = response.json()["runId"]
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                status = self.client.get("/v1/teams/" + run_id, headers={
                    "Authorization": "Bearer " + token
                }).json()
                if status["status"] == "completed":
                    break
                time.sleep(0.02)
        self.assertEqual(status["status"], "failed", status)
        self.assertEqual(status["errorCode"], "team_incomplete")
        self.assertEqual(status["report"]["executions"][0]["status"], "failed")
        self.assertEqual(status["report"]["reviewStatus"], "failed")
        events = self.client.get("/v1/teams/" + run_id + "/events", headers={
            "Authorization": "Bearer " + token
        }).json()["events"]
        task_events = [event["eventType"] for event in events if event["eventType"].startswith("team.task.")]
        self.assertIn("team.task.failed", task_events)
        self.assertNotIn("team.task.completed", task_events)

    def test_team_routes_reject_non_owner_identity_and_workspace(self):
        owner = self.owner_token()
        other_owner = self.owner_token("other", "personal", "team-route-session-other")
        other_workspace = self.owner_token("owner", "work", "team-route-session-work")
        with patch.object(app, "_run_agent", new=AsyncMock(return_value={
            "text": "done", "provider": "gemini", "finishReason": "stop", "toolCalls": []
        })):
            response = self.client.post("/v1/teams/run", headers={
                "Authorization": "Bearer " + owner
            }, json={
                "goal": "Private owner run",
                "tasks": [{"id": "one", "title": "One", "description": "Do one",
                           "assignedTo": "scout"}],
                "requireIndependentReview": False
            })
            self.assertEqual(response.status_code, 202)
            run_id = response.json()["runId"]
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                status = self.client.get("/v1/teams/" + run_id, headers={
                    "Authorization": "Bearer " + owner
                }).json()
                if status["status"] == "completed":
                    break
                time.sleep(0.02)
            self.assertEqual(status["status"], "completed", status)

        for token in (other_owner, other_workspace):
            headers = {"Authorization": "Bearer " + token}
            # The gateway is intentionally single-owner: alternate subject/workspace
            # identities are rejected by session verification before route lookup.
            self.assertEqual(self.client.get("/v1/teams/" + run_id, headers=headers).status_code, 401)
            self.assertEqual(self.client.get("/v1/teams/" + run_id + "/events", headers=headers).status_code, 401)
            self.assertEqual(self.client.post("/v1/teams/" + run_id + "/cancel", headers=headers).status_code, 401)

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



    def test_agent_proposal_creates_pending_review_without_committing(self):
        token = self.owner_token()
        generated = {
            "path": "Universal-AI-Assistant/README.md",
            "content": "# AI drafted change\n",
            "message": "Draft README improvement"
        }
        stored = {
            "proposalId": "a" * 32,
            "path": generated["path"],
            "contentSha256": "b" * 64,
            "message": generated["message"],
            "status": "pending",
            "createdAt": "2026-11-23T00:00:00+00:00",
            "expiresAt": "2026-11-24T00:00:00+00:00",
            "preview": generated["content"],
        }
        with patch.object(app.github_bridge, "read_file", new=AsyncMock(return_value={
            "content": "# Existing README\n", "sha": "c" * 40
        })), patch.object(app.github_proposals, "create", new=AsyncMock(return_value=stored)) as create, \
             patch.object(app, "_run_agent", new=AsyncMock(return_value={
                 "text": json.dumps(generated), "finishReason": "stop"
             })) as runner:
            response = self.client.post(
                "/v1/agents/forge/propose",
                headers={"Authorization": "Bearer " + token},
                json={"taskId": "proposal-test-001", "path": generated["path"], "goal": "Improve the readme"}
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["requiresOwnerApproval"])
        self.assertEqual(response.json()["proposal"]["status"], "pending")
        create.assert_awaited_once_with(generated["path"], generated["content"], generated["message"])
        runner.assert_awaited_once()

    def test_agent_proposal_rejects_path_mismatch_and_non_engineering_agent(self):
        token = self.owner_token()
        headers = {"Authorization": "Bearer " + token}
        with patch.object(app.github_bridge, "read_file", new=AsyncMock(return_value={
            "content": "old", "sha": "d" * 40
        })), patch.object(app, "_run_agent", new=AsyncMock(return_value={
            "text": json.dumps({
                "path": "Universal-AI-Assistant/other.md",
                "content": "changed",
                "message": "Wrong target"
            }), "finishReason": "stop"
        })), patch.object(app.github_proposals, "create", new=AsyncMock()) as create:
            mismatch = self.client.post(
                "/v1/agents/forge/propose", headers=headers,
                json={"taskId": "proposal-test-002", "path": "Universal-AI-Assistant/README.md", "goal": "Change README"}
            )
        self.assertEqual(mismatch.status_code, 422)
        create.assert_not_awaited()
        denied = self.client.post(
            "/v1/agents/scout/propose", headers=headers,
            json={"taskId": "proposal-test-003", "path": "Universal-AI-Assistant/README.md", "goal": "Change README"}
        )
        self.assertEqual(denied.status_code, 403)


    def test_gateway_runs_all_eight_specialists_then_independent_skeptic(self):
        specialist_ids = ["mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel"]
        prompts = []
        async def fake_run(agent_id, request, principal):
            prompt = request.messages[0].content
            prompts.append((agent_id, prompt))
            if agent_id == "skeptic":
                for specialist in specialist_ids:
                    self.assertIn("Finding from " + specialist, prompt)
                return {"text": json.dumps({
                    "approved": True, "summary": "Eight specialist results reviewed.", "findings": []
                }), "finishReason": "stop"}
            return {"text": "Finding from " + agent_id, "provider": "gemini",
                    "finishReason": "stop", "toolCalls": []}

        tasks = []
        previous = None
        for specialist in specialist_ids:
            task_id = "full-" + specialist
            item = {"id": task_id, "title": "Work: " + specialist,
                    "description": "Complete the " + specialist + " specialist stage.",
                    "assignedTo": specialist}
            if previous:
                item["dependsOn"] = [previous]
            tasks.append(item)
            previous = task_id

        token = self.owner_token()
        with patch.object(app, "_run_agent", new=AsyncMock(side_effect=fake_run)) as runner:
            response = self.client.post("/v1/teams/run", headers={
                "Authorization": "Bearer " + token
            }, json={"goal": "Full specialist integration", "tasks": tasks})
            self.assertEqual(response.status_code, 202, response.text)
            run_id = response.json()["runId"]
            deadline = time.monotonic() + 5
            status = None
            while time.monotonic() < deadline:
                status = self.client.get("/v1/teams/" + run_id, headers={
                    "Authorization": "Bearer " + token
                }).json()
                if status["status"] in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(0.02)

        self.assertEqual(status["status"], "completed", status)
        self.assertEqual(status["report"]["completed"], 8)
        self.assertEqual(status["report"]["total"], 8)
        self.assertEqual(status["report"]["reviewStatus"], "passed")
        self.assertEqual(runner.await_count, 9)
        self.assertEqual([agent for agent, _ in prompts], specialist_ids + ["skeptic"])
        for index in range(1, len(specialist_ids)):
            self.assertIn("Finding from " + specialist_ids[index - 1], prompts[index][1])

if __name__ == "__main__":
    unittest.main()
