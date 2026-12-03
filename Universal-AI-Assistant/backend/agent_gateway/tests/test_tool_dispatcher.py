from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

import tool_dispatcher


PLAYBOOKS = {
    "atlas": {"allowedOperations": ["apk.inspect", "source.semgrep"]},
    "mira": {"allowedOperations": []},
}
JOB_ID = "2f2c5d6a-1f87-4bd8-ae9e-8a11c7c9ab31"


class ToolDispatcherTests(unittest.TestCase):
    def test_allowed_agent_dispatches_typed_operation(self):
        with patch.object(tool_dispatcher.worker_bridge, "run_job", new=AsyncMock(return_value={
            "job_id": JOB_ID, "status": "completed", "operation": "apk.inspect"
        })) as run:
            result = asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, "atlas", "apk.inspect", JOB_ID, "upload/app.apk"))
        run.assert_awaited_once_with(JOB_ID, "apk.inspect", "upload/app.apk")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["execution"], "private-typed-worker")

    def test_agent_cannot_use_operation_outside_its_playbook(self):
        with patch.object(tool_dispatcher.worker_bridge, "run_job", new=AsyncMock()) as run:
            with self.assertRaises(tool_dispatcher.ToolDispatchError) as raised:
                asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, "mira", "apk.inspect", JOB_ID, "upload/app.apk"))
        self.assertEqual(raised.exception.status_code, 403)
        run.assert_not_awaited()

    def test_unknown_and_unlisted_operations_are_rejected(self):
        for agent, operation in (("missing", "apk.inspect"), ("atlas", "shell.exec")):
            with self.subTest(agent=agent, operation=operation):
                with self.assertRaises(tool_dispatcher.ToolDispatchError):
                    asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, agent, operation, JOB_ID, "upload/app.apk"))

    def test_invalid_job_ids_and_traversal_paths_are_rejected(self):
        for job_id, path in (("not-a-uuid", "upload/app.apk"), (JOB_ID, "../secret"), (JOB_ID, "/etc/passwd")):
            with self.subTest(job_id=job_id, path=path):
                with self.assertRaises(tool_dispatcher.ToolDispatchError):
                    asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, "atlas", "apk.inspect", job_id, path))

    def test_dispatch_rejects_worker_job_identity_operation_and_status_mismatch(self):
        for result in (
            {"job_id":"12345678-1234-4234-8234-123456789012","status":"completed"},
            {"job_id":JOB_ID,"status":"completed","operation":"source.semgrep"},
            {"job_id":JOB_ID,"status":"unknown"},
            {"job_id":JOB_ID,"status":[]},
            {"job_id":JOB_ID},
        ):
            with patch.object(tool_dispatcher.worker_bridge, "run_job", new=AsyncMock(return_value=result)):
                with self.subTest(result=result), self.assertRaises(tool_dispatcher.ToolDispatchError) as raised:
                    asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, "atlas", "apk.inspect", JOB_ID, "upload/app.apk"))
            self.assertEqual(raised.exception.status_code, 502)

    def test_worker_failure_is_sanitized_and_propagated(self):
        with patch.object(tool_dispatcher.worker_bridge, "run_job", new=AsyncMock(
            side_effect=HTTPException(status_code=503, detail="Private tool worker is not configured.")
        )):
            with self.assertRaises(tool_dispatcher.ToolDispatchError) as raised:
                asyncio.run(tool_dispatcher.dispatch(PLAYBOOKS, "atlas", "apk.inspect", JOB_ID, "upload/app.apk"))
        self.assertEqual(raised.exception.status_code, 503)
        self.assertIn("not configured", raised.exception.public_message)


if __name__ == "__main__":
    unittest.main()
