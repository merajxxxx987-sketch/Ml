import io
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from artifact_store import ArtifactStore
from retention_scheduler import RetentionScheduler


def zip_payload():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("main.py", b"print('safe')")
    return out.getvalue()


class RetentionSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = ArtifactStore(root / "objects", root / "db.sqlite3")
        self.payload = zip_payload()
        self.expired_at = datetime.now(timezone.utc) + timedelta(days=31)

    def tearDown(self):
        self.temp.cleanup()

    def add_expired(self, name):
        item = self.store.ingest(
            actor_id="owner", workspace_id="workspace", kind="source_archive",
            original_name=name, stream=io.BytesIO(self.payload))
        with self.store._connect() as db:
            db.execute("UPDATE artifacts SET expires_at=? WHERE artifact_id=?",
                       ("2000-01-01T00:00:00+00:00", item.artifact_id))
        return item

    def test_initializes_singleton_lease_row(self):
        scheduler = RetentionScheduler(self.store, batch_size=1, lease_seconds=30)
        with self.store._connect() as db:
            rows = db.execute(
                "SELECT singleton, owner_token, lease_until FROM artifact_retention_lock"
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["singleton"], 1)
        self.assertIsNone(rows[0]["owner_token"])
        self.assertTrue(rows[0]["lease_until"])
        self.assertTrue(scheduler._acquire("test-owner"))
        self.assertFalse(scheduler._acquire("competing-owner"))
        scheduler._release("test-owner")

    def test_scheduler_processes_bounded_batches_and_releases_lock(self):
        items = [self.add_expired(f"source-{i}.zip") for i in range(3)]
        scheduler = RetentionScheduler(self.store, batch_size=1, lease_seconds=30)
        first = scheduler.run(max_batches=2)
        self.assertTrue(first.acquired)
        self.assertEqual(first.batches, 2)
        self.assertEqual(first.deleted_count, 2)
        remaining = {item.artifact_id for item in items} - set(first.artifact_ids)
        self.assertEqual(len(remaining), 1)
        second = scheduler.run(max_batches=2)
        self.assertTrue(second.acquired)
        self.assertEqual(set(second.artifact_ids), remaining)
        third = scheduler.run(max_batches=2)
        self.assertEqual(third.deleted_count, 0)

    def test_completed_tombstones_do_not_starve_later_expired_objects(self):
        first = self.add_expired("first.zip")
        second = self.add_expired("second.zip")
        scheduler = RetentionScheduler(self.store, batch_size=1, lease_seconds=30)
        first_batch = scheduler.run(max_batches=1)
        second_batch = scheduler.run(max_batches=1)
        self.assertEqual(first_batch.deleted_count, 1)
        self.assertEqual(second_batch.deleted_count, 1)
        self.assertEqual(set(first_batch.artifact_ids + second_batch.artifact_ids),
                         {first.artifact_id, second.artifact_id})

    def test_overlapping_scheduler_run_is_rejected(self):
        scheduler = RetentionScheduler(self.store, batch_size=1, lease_seconds=30)
        entered = threading.Event()
        release = threading.Event()
        original = self.store.purge_expired

        def blocked_purge(**kwargs):
            entered.set()
            release.wait(timeout=5)
            return original(**kwargs)

        outcome = []
        with patch.object(self.store, "purge_expired", side_effect=blocked_purge):
            thread = threading.Thread(target=lambda: outcome.append(scheduler.run(max_batches=1)))
            thread.start()
            self.assertTrue(entered.wait(timeout=5))
            competing = RetentionScheduler(self.store, batch_size=1, lease_seconds=30).run()
            self.assertFalse(competing.acquired)
            release.set()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(outcome[0].acquired)

    def test_failed_unlink_is_retried_by_next_run(self):
        item = self.add_expired("retry.zip")
        scheduler = RetentionScheduler(self.store, batch_size=1, lease_seconds=30)
        original_unlink = Path.unlink
        failed = {"value": False}

        def fail_once(path, *args, **kwargs):
            if path.name == item.artifact_id + ".zip" and not failed["value"]:
                failed["value"] = True
                raise OSError("simulated interrupted unlink")
            return original_unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fail_once):
            with self.assertRaises(OSError):
                scheduler.run(max_batches=1)
        retry = scheduler.run(max_batches=1)
        self.assertTrue(retry.acquired)
        self.assertEqual(retry.artifact_ids, (item.artifact_id,))
        metadata = self.store.get_metadata(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="workspace")
        self.assertEqual(metadata.status, "deleted")
        self.assertFalse((self.store.root / (item.artifact_id + ".zip")).exists())

    def test_one_shot_cli_uses_bounded_environment_and_emits_summary(self):
        import json
        import retention_scheduler
        from types import SimpleNamespace

        expected = SimpleNamespace(
            acquired=True, batches=2, deleted_count=3,
            artifact_ids=("a" * 36, "b" * 36, "c" * 36),
        )
        with patch.dict("os.environ", {
            "UAA_ARTIFACT_ROOT": self.temp.name + "/cli-objects",
            "UAA_ARTIFACT_DB_PATH": self.temp.name + "/cli.sqlite3",
            "UAA_ARTIFACT_RETENTION_DAYS": "45",
            "UAA_RETENTION_BATCH_SIZE": "7",
            "UAA_RETENTION_LEASE_SECONDS": "60",
            "UAA_RETENTION_MAX_BATCHES": "4",
        }, clear=False), \\
             patch.object(retention_scheduler, "ArtifactStore") as store_factory, \\
             patch.object(retention_scheduler, "RetentionScheduler") as scheduler_factory, \\
             patch("builtins.print") as output:
            scheduler_factory.return_value.run.return_value = expected
            retention_scheduler.main()

        store_factory.assert_called_once_with(
            self.temp.name + "/cli-objects", self.temp.name + "/cli.sqlite3",
            retention_days=45,
        )
        scheduler_factory.assert_called_once_with(
            store_factory.return_value, batch_size=7, lease_seconds=60,
        )
        scheduler_factory.return_value.run.assert_called_once_with(max_batches=4)
        payload = json.loads(output.call_args.args[0])
        self.assertEqual(payload["deleted_count"], 3)
        self.assertEqual(payload["artifact_ids"], list(expected.artifact_ids))

    def test_rejects_invalid_scheduler_limits_and_naive_time(self):
        with self.assertRaises(ValueError):
            RetentionScheduler(self.store, batch_size=0)
        scheduler = RetentionScheduler(self.store)
        with self.assertRaises(ValueError):
            scheduler.run(now=datetime(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
