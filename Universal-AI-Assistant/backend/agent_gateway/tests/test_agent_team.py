import unittest
from agent_team import TeamPlanError, execute_team, validate_team_plan


def task(task_id, agent="atlas", dependencies=None):
    return {"id": task_id, "title": task_id, "description": "Handle " + task_id,
            "assignedTo": agent, "dependsOn": dependencies or []}


class AgentTeamTests(unittest.IsolatedAsyncioTestCase):
    async def test_dependency_handoff_reaches_next_agent(self):
        received = []
        async def run(agent_id, task_id, prompt):
            received.append((agent_id, task_id, prompt))
            return {"agentId": agent_id, "taskId": task_id, "text": "Finding from " + task_id}
        async def review(agent_id, prompt):
            self.assertEqual(agent_id, "skeptic")
            self.assertIn("Finding from research", prompt)
            return {"text": '{"approved":true,"summary":"Looks complete.","findings":[]}'}
        report = await execute_team("Complete the feature", [
            task("research", "scout"),
            task("verify", "verity", ["research"]),
        ], run, review)
        self.assertEqual(report["reviewStatus"], "passed")
        self.assertEqual(report["completed"], 2)
        self.assertIn("Finding from research", received[1][2])

    async def test_failed_dependency_blocks_child_but_unrelated_task_runs(self):
        called = []
        async def run(agent_id, task_id, prompt):
            called.append(task_id)
            if task_id == "broken":
                raise RuntimeError("provider unavailable")
            return {"agentId": agent_id, "taskId": task_id, "text": "ok"}
        report = await execute_team("goal", [
            task("broken"), task("child", "forge", ["broken"]), task("other", "pixel")
        ], run, require_review=False)
        statuses = {item["taskId"]: item["status"] for item in report["executions"]}
        self.assertEqual(statuses, {"broken": "failed", "child": "blocked", "other": "completed"})
        self.assertNotIn("child", called)
        self.assertIn("other", called)

    async def test_bad_plan_is_rejected_before_any_agent_call(self):
        called = False
        async def run(*_args):
            nonlocal called
            called = True
            return {}
        with self.assertRaises(TeamPlanError):
            await execute_team("goal", [task("a", dependencies=["b"]), task("b", dependencies=["a"])], run)
        self.assertFalse(called)

    async def test_failed_task_marks_independent_review_failed(self):
        async def run(agent_id, task_id, prompt):
            raise RuntimeError("provider credential should never be exposed")
        async def review(*_args):
            self.fail("Skeptic must not review an incomplete team result")
        report = await execute_team("goal", [task("broken")], run, review)
        self.assertEqual(report["reviewStatus"], "failed")
        self.assertEqual(report["review"]["agentId"], "skeptic")
        self.assertNotIn("credential", report["executions"][0]["error"])

    async def test_missing_independent_reviewer_fails_closed(self):
        async def run(agent_id, task_id, prompt):
            return {"agentId": agent_id, "taskId": task_id, "text": "complete"}
        report = await execute_team("goal", [task("one")], run, require_review=True)
        self.assertEqual(report["reviewStatus"], "failed")
        self.assertIn("unavailable", report["review"]["error"])

    async def test_skeptic_cannot_be_assigned_when_independent_review_is_required(self):
        self.assertTrue(any("Skeptic" in item for item in validate_team_plan(
            "goal", [task("review", "skeptic")], True
        )))

    async def test_mismatched_agent_response_fails_closed(self):
        async def run(agent_id, task_id, prompt):
            return {"agentId": "mira", "taskId": task_id, "text": "forged"}
        report = await execute_team("goal", [task("one", "forge")], run, require_review=False)
        self.assertEqual(report["executions"][0]["status"], "failed")

    async def test_oversized_agent_handoff_is_rejected_and_child_is_blocked(self):
        called = []
        async def run(agent_id, task_id, prompt):
            called.append(task_id)
            return {"agentId": agent_id, "taskId": task_id, "text": "x" * 1001}
        report = await execute_team("goal", [task("first", "scout"), task("second", "forge", ["first"])], run, require_review=False)
        statuses = {item["taskId"]: item["status"] for item in report["executions"]}
        self.assertEqual(statuses, {"first": "failed", "second": "blocked"})
        self.assertEqual(called, ["first"])

    async def test_invalid_dependency_identifier_is_rejected(self):
        errors = validate_team_plan("goal", [task("safe", "scout", ["../unsafe"])], False)
        self.assertTrue(any("invalid dependencies" in item for item in errors))

    async def test_reviewer_output_obeys_mobile_contract_limits(self):
        async def run(agent_id, task_id, prompt):
            return {"agentId": agent_id, "taskId": task_id, "text": "complete"}
        async def review(*_args):
            return {"text": __import__("json").dumps({"approved": True, "summary": "x" * 2001, "findings": []})}
        report = await execute_team("goal", [task("one", "forge")], run, review)
        self.assertEqual(report["reviewStatus"], "failed")

    async def test_oversized_raw_reviewer_response_fails_closed(self):
        async def run(agent_id, task_id, prompt):
            return {"agentId": agent_id, "taskId": task_id, "text": "complete"}
        async def review(*_args):
            return {"text": " " * 16001}
        report = await execute_team("goal", [task("one", "forge")], run, review)
        self.assertEqual(report["reviewStatus"], "failed")
        self.assertIn("ValueError", report["review"]["error"])

    async def test_reviewer_findings_are_bounded(self):
        async def run(agent_id, task_id, prompt):
            return {"agentId": agent_id, "taskId": task_id, "text": "complete"}
        async def review(*_args):
            return {"text": __import__("json").dumps({"approved": True, "summary": "Reviewed", "findings": ["x"] * 21})}
        report = await execute_team("goal", [task("one", "forge")], run, review)
        self.assertEqual(report["reviewStatus"], "failed")


    async def test_unhashable_agent_assignment_is_rejected_as_plan_error(self):
        malformed = task("bad")
        malformed["assignedTo"] = ["atlas"]
        self.assertTrue(any("unknown agent" in item for item in validate_team_plan(
            "goal", [malformed], False
        )))
        called = False
        async def run(*_args):
            nonlocal called
            called = True
            return {}
        with self.assertRaises(TeamPlanError):
            await execute_team("goal", [malformed], run, require_review=False)
        self.assertFalse(called)


    async def test_full_eight_agent_chain_hands_off_results_to_independent_skeptic(self):
        agent_ids = ["mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel"]
        received = []
        async def run(agent_id, task_id, prompt):
            received.append((agent_id, task_id, prompt))
            return {"agentId": agent_id, "taskId": task_id, "text": "Verified finding from " + agent_id}
        async def review(agent_id, prompt):
            self.assertEqual(agent_id, "skeptic")
            for agent_id in agent_ids:
                self.assertIn("Verified finding from " + agent_id, prompt)
            return {"text": '{"approved":true,"summary":"All eight specialist handoffs verified.","findings":[]}'}

        tasks = []
        previous = None
        for index, agent_id in enumerate(agent_ids):
            task_id = "agent-" + agent_id
            tasks.append(task(task_id, agent_id, [previous] if previous else []))
            previous = task_id

        report = await execute_team("Run the complete specialist chain", tasks, run, review)
        self.assertEqual([item[0] for item in received], agent_ids)
        self.assertEqual(report["completed"], 8)
        self.assertEqual(report["total"], 8)
        self.assertEqual(report["reviewStatus"], "passed")
        self.assertEqual(report["review"]["agentId"], "skeptic")
        for index in range(1, len(received)):
            self.assertIn("Verified finding from " + agent_ids[index - 1], received[index][2])

if __name__ == "__main__":
    unittest.main()
