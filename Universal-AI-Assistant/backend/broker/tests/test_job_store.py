import tempfile
import unittest
from pathlib import Path

from audit_log import AuditLog
from job_store import Conflict, JobStore, Unauthorized, _iso, _now


class JobStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = JobStore(Path(self.temp.name) / "broker.sqlite3")
        self.common = dict(
            actor_id="owner-1", workspace_id="workspace-1",
            operation="apk.inspect", artifact_id="artifact-1",
            input_sha256="a" * 64, idempotency_key="request-1",
        )

    def tearDown(self):
        self.temp.cleanup()

    def create(self):
        return self.store.create_job(**self.common)

    def test_create_and_idempotent_retry(self):
        first = self.create()
        second = self.create()
        self.assertEqual(first.job_id, second.job_id)
        self.assertEqual(first.status, "queued")

    def test_idempotency_key_cannot_be_reused_for_different_input(self):
        self.create()
        changed = {**self.common, "input_sha256": "b" * 64}
        with self.assertRaises(Conflict):
            self.store.create_job(**changed)

    def test_idempotent_retry_normalizes_uppercase_sha256(self):
        first = self.create()
        retry = self.store.create_job(**{**self.common, "input_sha256": "A" * 64})
        self.assertEqual(first.job_id, retry.job_id)

    def test_rejects_non_finite_json_results(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a")
        with self.assertRaises(ValueError):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
                result={"score": float("nan")},
            )

    def test_rejects_malformed_worker_identity_without_crashing(self):
        with self.assertRaises(ValueError):
            self.store.claim_next(worker_id=None)

    def test_rejects_non_allowlisted_operation(self):
        with self.assertRaises(ValueError):
            self.store.create_job(**{**self.common, "operation": "shell.exec"})

    def test_worker_lease_and_completion(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        self.assertEqual(lease.job.job_id, job.job_id)
        self.assertEqual(lease.job.status, "leased")
        running = self.store.mark_running(
            job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token
        )
        self.assertEqual(running.status, "running")
        completed = self.store.complete(
            job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
            result={"status": "ok", "finding_count": 0},
        )
        self.assertEqual(completed.status, "succeeded")
        self.assertEqual(completed.result["finding_count"], 0)
        self.assertIsNone(self.store.claim_next(worker_id="worker-b"))

    def test_worker_state_machine_rejects_duplicate_start_and_finish_before_start(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a")
        with self.assertRaises(Conflict):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a",
                lease_token=lease.lease_token, result={"ok": True},
            )
        self.store.mark_running(
            job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
        )
        with self.assertRaises(Conflict):
            self.store.mark_running(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
            )
        completed = self.store.complete(
            job_id=job.job_id, worker_id="worker-a",
            lease_token=lease.lease_token, result={"ok": True},
        )
        self.assertEqual(completed.status, "succeeded")

    def test_worker_can_renew_active_lease_and_old_token_remains_valid(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        renewed = self.store.renew_lease(
            job_id=job.job_id, worker_id="worker-a",
            lease_token=lease.lease_token, lease_seconds=120,
        )
        self.assertEqual(renewed.lease_token, lease.lease_token)
        self.assertGreater(renewed.expires_at, lease.expires_at)
        running = self.store.mark_running(
            job_id=job.job_id, worker_id="worker-a", lease_token=renewed.lease_token)
        self.assertEqual(running.status, "running")
        audit = AuditLog(self.store.database)
        events = audit.list_events(actor_id="owner-1", workspace_id="workspace-1")
        self.assertIn("job.heartbeat", [event["event_type"] for event in events])
        self.assertTrue(audit.verify_chain())

    def test_expired_lease_cannot_be_renewed(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        with self.store._connect() as db:
            db.execute("UPDATE jobs SET lease_expires_at=? WHERE job_id=?",
                       ("2000-01-01T00:00:00+00:00", job.job_id))
        with self.assertRaises(Unauthorized):
            self.store.renew_lease(job_id=job.job_id, worker_id="worker-a",
                                   lease_token=lease.lease_token, lease_seconds=120)

    def test_wrong_or_expired_lease_is_rejected(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        with self.assertRaises(Unauthorized):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a", lease_token="wrong-token",
                result={"status": "ok"},
            )
        with self.store._connect() as db:
            db.execute("UPDATE jobs SET lease_expires_at=? WHERE job_id=?",
                       (_iso(_now().replace(year=_now().year - 1)), job.job_id))
        with self.assertRaises(Unauthorized):
            self.store.mark_running(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token
            )

    def test_expired_lease_is_requeued(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        with self.store._connect() as db:
            db.execute("UPDATE jobs SET lease_expires_at=? WHERE job_id=?",
                       ("2000-01-01T00:00:00+00:00", job.job_id))
        next_lease = self.store.claim_next(worker_id="worker-b", lease_seconds=30)
        self.assertEqual(next_lease.job.job_id, job.job_id)
        self.assertEqual(next_lease.job.attempt, 2)
        with self.assertRaises(Unauthorized):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
                result={"status": "stale"},
            )

    def test_cancel_requires_owning_actor_and_revokes_lease(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a", lease_seconds=30)
        with self.assertRaises(Unauthorized):
            self.store.cancel(job_id=job.job_id, actor_id="other-user")
        cancelled = self.store.cancel(job_id=job.job_id, actor_id="owner-1")
        self.assertEqual(cancelled.status, "cancelled")
        with self.assertRaises(Unauthorized):
            self.store.mark_running(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token
            )
        with self.assertRaises(Unauthorized):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a",
                lease_token=lease.lease_token, result={"late": True},
            )
        self.assertEqual(self.store.get_job(job_id=job.job_id, actor_id="owner-1").status,
                         "cancelled")

    def test_result_size_is_bounded(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a")
        with self.assertRaises(ValueError):
            self.store.complete(
                job_id=job.job_id, worker_id="worker-a", lease_token=lease.lease_token,
                result={"payload": "x" * (256 * 1024)},
            )

    def test_job_lifecycle_audit_is_atomic_and_hash_chained(self):
        job = self.create()
        lease = self.store.claim_next(worker_id="worker-a")
        self.store.mark_running(job_id=job.job_id, worker_id="worker-a",
                                lease_token=lease.lease_token)
        self.store.complete(job_id=job.job_id, worker_id="worker-a",
                            lease_token=lease.lease_token, result={"ok": True})
        audit = AuditLog(self.store.database)
        events = audit.list_events(actor_id="owner-1", workspace_id="workspace-1")
        self.assertEqual(
            [event["event_type"] for event in events],
            ["job.created", "job.leased", "job.started", "job.succeeded"],
        )
        self.assertTrue(audit.verify_chain())

    def test_cancel_event_is_written_in_same_database(self):
        job = self.create()
        self.store.cancel(job_id=job.job_id, actor_id="owner-1")
        audit = AuditLog(self.store.database)
        events = audit.list_events(actor_id="owner-1", workspace_id="workspace-1")
        self.assertEqual(events[-1]["event_type"], "job.cancelled")
        self.assertEqual(events[-1]["resource_id"], job.job_id)


if __name__ == "__main__":
    unittest.main()
