from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest.mock import patch

import tool_audit


class ToolAuditTests(unittest.TestCase):
    def test_persists_safe_events_and_lists_by_task(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "UAA_TOOL_AUDIT_DB_PATH": os.path.join(directory, "audit.sqlite3"),
            "UAA_DATABASE_URL": "",
        }):
            job = "12345678-1234-1234-1234-123456789012"
            tool_audit.record_event("task_1", "atlas", "tool.completed", operation="apk.inspect",
                                    job_id=job, status="completed",
                                    metadata={"provider": "gemini", "secret": "must-not-persist"}, now=100)
            rows = tool_audit.list_events(limit=10, task_id="task_1")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["jobId"], job)
            self.assertEqual(rows[0]["metadata"], {"provider": "gemini"})
            self.assertNotIn("secret", rows[0]["metadata"])

    def test_cancellable_job_lookup_stops_after_terminal_event(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "UAA_TOOL_AUDIT_DB_PATH": os.path.join(directory, "audit.sqlite3"),
            "UAA_DATABASE_URL": "",
        }):
            job = "12345678-1234-1234-1234-123456789012"
            tool_audit.record_event("task_1", "atlas", "tool.requested",
                                    operation="apk.inspect", job_id=job, status="requested", now=100)
            self.assertEqual(tool_audit.get_cancellable_job(job)["task_id"], "task_1")
            tool_audit.record_event("task_1", "atlas", "tool.completed",
                                    operation="apk.inspect", job_id=job, status="completed", now=101)
            self.assertIsNone(tool_audit.get_cancellable_job(job))

    def test_failed_cancellation_can_retry_but_terminal_job_cannot(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "UAA_TOOL_AUDIT_DB_PATH": os.path.join(directory, "audit.sqlite3"),
            "UAA_DATABASE_URL": "",
        }):
            job = "32345678-1234-4234-8234-123456789012"
            now = int(time.time())
            tool_audit.record_event("task_retry", "atlas", "tool.requested",
                                    operation="apk.inspect", job_id=job, status="requested", now=now)
            tool_audit.record_event("task_retry", "atlas", "tool.cancel_requested",
                                    operation="apk.inspect", job_id=job, status="cancel_requested", now=now)
            self.assertIsNone(tool_audit.get_cancellable_job(job))
            tool_audit.record_event("task_retry", "atlas", "tool.cancel_failed",
                                    operation="apk.inspect", job_id=job, status="failed", now=now)
            self.assertEqual(tool_audit.get_cancellable_job(job)["task_id"], "task_retry")
            tool_audit.record_event("task_retry", "atlas", "tool.completed",
                                    operation="apk.inspect", job_id=job, status="completed", now=now)
            self.assertIsNone(tool_audit.get_cancellable_job(job))

    def test_begin_cancellation_is_single_use_and_failed_attempt_can_retry(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "UAA_TOOL_AUDIT_DB_PATH": os.path.join(directory, "audit.sqlite3"),
            "UAA_DATABASE_URL": "",
        }):
            job = "42345678-1234-4234-8234-123456789012"
            now = int(time.time())
            tool_audit.record_event("task_atomic", "atlas", "tool.requested",
                                    operation="apk.inspect", job_id=job, status="requested", now=now)
            persisted = tool_audit.list_events(limit=10)
            self.assertEqual(len(persisted), 1, persisted)
            self.assertTrue(any(event["jobId"] == job and event["eventType"] == "tool.requested"
                                for event in persisted), persisted)
            self.assertIsNotNone(tool_audit.get_cancellable_job(job), persisted)
            self.assertEqual(tool_audit.begin_cancellation(job)["task_id"], "task_atomic")
            self.assertIsNone(tool_audit.begin_cancellation(job))
            tool_audit.record_event("task_atomic", "atlas", "tool.cancel_failed",
                                    operation="apk.inspect", job_id=job, status="failed", now=now)
            self.assertEqual(tool_audit.begin_cancellation(job)["task_id"], "task_atomic")
            tool_audit.record_event("task_atomic", "atlas", "tool.completed",
                                    operation="apk.inspect", job_id=job, status="completed", now=now)
            self.assertIsNone(tool_audit.begin_cancellation(job))

    def test_rejects_invalid_event_and_bad_job_id(self):
        with self.assertRaises(ValueError):
            tool_audit.record_event("task", "atlas", "shell.executed")
        with self.assertRaises(ValueError):
            tool_audit.record_event("task", "atlas", "tool.completed", operation="apk.inspect", job_id="not-a-uuid")

    def test_retention_prunes_old_events(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "UAA_TOOL_AUDIT_DB_PATH": os.path.join(directory, "audit.sqlite3"),
            "UAA_DATABASE_URL": "",
        }):
            tool_audit.record_event("task", "atlas", "task.started", now=1)
            tool_audit.record_event("task", "atlas", "task.completed", now=31 * 86400)
            self.assertEqual(len(tool_audit.list_events()), 1)
            self.assertEqual(tool_audit.list_events()[0]["eventType"], "task.completed")


if __name__ == "__main__":
    unittest.main()
