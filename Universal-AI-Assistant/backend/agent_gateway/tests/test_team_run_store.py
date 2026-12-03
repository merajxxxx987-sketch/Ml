import os
import tempfile
import unittest
from unittest.mock import patch

import team_run_store


class TeamRunStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_TEAM_RUN_DB_PATH": self.temp.name + "/team.sqlite3"
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_run_state_events_and_report_are_persisted_and_owner_scoped(self):
        run = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Coordinate")
        run_id = run["runId"]
        self.assertEqual(run["status"], "queued")
        self.assertTrue(team_run_store.mark_running(run_id, "owner", "personal"))
        team_run_store.update_task(run_id, "owner", "personal", "research", "running")
        team_run_store.update_task(run_id, "owner", "personal", "research", "completed")
        report = {"accepted": True, "completed": 1, "total": 1, "reviewStatus": "passed"}
        team_run_store.finish_run(run_id, "owner", "personal", report)
        loaded = team_run_store.get_run(run_id, "owner", "personal")
        self.assertEqual(loaded["status"], "completed")
        self.assertEqual(loaded["report"], report)
        events = team_run_store.list_events(run_id, "owner", "personal")
        self.assertEqual(events[0]["eventType"], "team.queued")
        self.assertEqual(events[-1]["eventType"], "team.completed")
        with self.assertRaises(KeyError):
            team_run_store.get_run(run_id, "another-owner", "personal")

    def test_active_run_capacity_is_bounded_per_owner(self):
        team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="One")
        team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Two")
        with self.assertRaisesRegex(RuntimeError, "team_run_capacity_reached"):
            team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Three")
        # Another workspace has an independent capacity bucket.
        other = team_run_store.create_run(actor_id="owner", workspace_id="work", goal="Other workspace")
        self.assertEqual(other["status"], "queued")

    def test_late_success_cannot_resurrect_a_cancelled_team_run(self):
        run = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Cancel race")
        run_id = run["runId"]
        self.assertTrue(team_run_store.mark_running(run_id, "owner", "personal"))
        requested = team_run_store.request_cancel(run_id, "owner", "personal")
        self.assertEqual(requested["status"], "cancel_requested")

        # Simulate a provider response arriving after the owner requested cancellation.
        team_run_store.update_task(run_id, "owner", "personal", "late-task", "completed")
        late_report = {"accepted": True, "completed": 1, "total": 1, "reviewStatus": "passed"}
        team_run_store.finish_run(run_id, "owner", "personal", late_report)

        loaded = team_run_store.get_run(run_id, "owner", "personal")
        self.assertEqual(loaded["status"], "cancelled")
        self.assertIsNone(loaded["report"])
        event_types = [item["eventType"] for item in team_run_store.list_events(
            run_id, "owner", "personal"
        )]
        self.assertIn("team.cancelled", event_types)
        self.assertNotIn("team.completed", event_types)

    def test_history_is_owner_and_workspace_scoped(self):
        owned = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Private goal")
        team_run_store.create_run(actor_id="other", workspace_id="personal", goal="Other goal")
        rows = team_run_store.list_runs("owner", "personal", limit=10)
        self.assertEqual([row["runId"] for row in rows], [owned["runId"]])
        self.assertEqual(rows[0]["goal"], "Private goal")
        with self.assertRaises(ValueError):
            team_run_store.list_runs("owner", "personal", limit=51)

    def test_cancel_request_and_gateway_restart_are_explicit_terminal_states(self):
        run = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Cancel me")
        run_id = run["runId"]
        team_run_store.mark_running(run_id, "owner", "personal")
        requested = team_run_store.request_cancel(run_id, "owner", "personal")
        self.assertEqual(requested["status"], "cancel_requested")
        self.assertTrue(team_run_store.is_cancel_requested(run_id))
        team_run_store.fail_run(run_id, "owner", "personal", "cancelled_by_owner")
        self.assertEqual(team_run_store.get_run(run_id, "owner", "personal")["status"], "cancelled")

        interrupted = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Restart me")
        self.assertTrue(team_run_store.mark_running(interrupted["runId"], "owner", "personal"))
        self.assertEqual(team_run_store.mark_active_interrupted(), 1)
        self.assertEqual(team_run_store.get_run(interrupted["runId"], "owner", "personal")["status"], "interrupted")


    def test_incomplete_or_rejected_review_report_cannot_be_marked_completed(self):
        incomplete = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Incomplete team")
        team_run_store.mark_running(incomplete["runId"], "owner", "personal")
        team_run_store.finish_run(incomplete["runId"], "owner", "personal", {
            "accepted": True, "completed": 1, "total": 2, "reviewStatus": "failed",
            "executions": [{"taskId": "first", "status": "completed"}, {"taskId": "second", "status": "failed"}]
        })
        loaded = team_run_store.get_run(incomplete["runId"], "owner", "personal")
        self.assertEqual(loaded["status"], "failed")
        self.assertEqual(loaded["errorCode"], "team_incomplete")
        self.assertEqual(loaded["report"]["completed"], 1)
        self.assertEqual(team_run_store.list_events(incomplete["runId"], "owner", "personal")[-1]["eventType"], "team.failed")

        rejected = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Review rejected")
        team_run_store.mark_running(rejected["runId"], "owner", "personal")
        team_run_store.finish_run(rejected["runId"], "owner", "personal", {
            "accepted": True, "completed": 1, "total": 1, "reviewStatus": "changes-requested"
        })
        rejected_loaded = team_run_store.get_run(rejected["runId"], "owner", "personal")
        self.assertEqual(rejected_loaded["status"], "failed")
        self.assertEqual(rejected_loaded["errorCode"], "review_not_approved")

        malformed = team_run_store.create_run(actor_id="owner", workspace_id="personal", goal="Malformed review")
        team_run_store.mark_running(malformed["runId"], "owner", "personal")
        team_run_store.finish_run(malformed["runId"], "owner", "personal", {
            "accepted": True, "completed": 1, "total": 1, "reviewStatus": ["passed"]
        })
        self.assertEqual(team_run_store.get_run(
            malformed["runId"], "owner", "personal"
        )["status"], "failed")

if __name__ == "__main__":
    unittest.main()
