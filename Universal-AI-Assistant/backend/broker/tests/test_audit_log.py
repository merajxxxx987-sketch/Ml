import sqlite3
import tempfile
import unittest
from pathlib import Path

from audit_log import AuditIntegrityError, AuditLog


class AuditLogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "audit.sqlite3"
        self.log = AuditLog(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_append_and_verify_hash_chain(self):
        first = self.log.append(event_type="artifact.ingested", actor_id="a", workspace_id="w",
                                resource_id="artifact-1", details={"sha256": "a" * 64})
        second = self.log.append(event_type="artifact.approved", actor_id="a", workspace_id="w",
                                 resource_id="artifact-1")
        self.assertEqual(second["previous_hash"], first["event_hash"])
        self.assertTrue(self.log.verify_chain())

    def test_workspace_scoped_listing_and_pagination(self):
        self.log.append(event_type="job.created", actor_id="a", workspace_id="w")
        self.log.append(event_type="job.started", actor_id="a", workspace_id="w")
        self.log.append(event_type="job.created", actor_id="a", workspace_id="other")
        page = self.log.list_events(actor_id="a", workspace_id="w", limit=1)
        self.assertEqual(len(page), 1)
        next_page = self.log.list_events(actor_id="a", workspace_id="w",
                                         after_sequence=page[0]["sequence"])
        self.assertEqual([e["event_type"] for e in next_page], ["job.started"])

    def test_unknown_event_and_oversized_details_are_rejected(self):
        with self.assertRaises(ValueError):
            self.log.append(event_type="arbitrary.shell", actor_id="a", workspace_id="w")
        with self.assertRaises(ValueError):
            self.log.append(event_type="job.created", actor_id="a", workspace_id="w",
                            details={"large": "x" * 17000})

    def test_events_cannot_be_updated_or_deleted(self):
        self.log.append(event_type="job.created", actor_id="a", workspace_id="w")
        with sqlite3.connect(self.db) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE audit_events SET event_type='job.failed'")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM audit_events")

    def test_chain_detects_database_tampering(self):
        self.log.append(event_type="job.created", actor_id="a", workspace_id="w")
        with sqlite3.connect(self.db) as db:
            db.execute("DROP TRIGGER audit_events_no_update")
            db.execute("UPDATE audit_events SET details_json='{\"tampered\":true}'")
        with self.assertRaises(AuditIntegrityError):
            self.log.verify_chain()


if __name__ == "__main__":
    unittest.main()
