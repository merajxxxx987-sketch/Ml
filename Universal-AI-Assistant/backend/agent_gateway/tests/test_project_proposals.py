import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch

import project_store
import project_proposals


class ProjectEditProposalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_PROJECT_DB_PATH": self.temp.name + "/projects.sqlite3",
            "UAA_PROJECT_PROPOSAL_DB_PATH": self.temp.name + "/proposals.sqlite3",
            "UAA_PROJECT_ROOT": self.temp.name + "/projects",
        }, clear=False)
        self.env.start()
        self.project = project_store.create_project("owner", "personal", "Editable", "python-cli")

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_proposal_is_preview_only_until_owner_approves(self):
        original = project_store.read_project_file(self.project["projectId"], "owner", "personal", "main.py")["content"]
        proposed = original + "\n# reviewed update\n"
        proposal = project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", proposed)
        self.assertEqual(proposal["status"], "pending")
        self.assertEqual(project_store.read_project_file(self.project["projectId"], "owner", "personal", "main.py")["content"], original)
        approved = project_proposals.approve_proposal(self.project["projectId"], proposal["proposalId"], "owner", "personal")
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(project_store.read_project_file(self.project["projectId"], "owner", "personal", "main.py")["content"], proposed)

    def test_stale_proposal_cannot_overwrite_newer_file(self):
        proposal = project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", "print('proposed')\n")
        path = os.path.join(self.temp.name, "projects", self.project["projectId"], "main.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("print('owner changed this')\n")
        with self.assertRaisesRegex(ValueError, "proposal_stale_base"):
            project_proposals.approve_proposal(self.project["projectId"], proposal["proposalId"], "owner", "personal")
        self.assertEqual(project_store.read_project_file(self.project["projectId"], "owner", "personal", "main.py")["content"], "print('owner changed this')\n")

    def test_proposals_are_owner_workspace_scoped_and_single_use(self):
        proposal = project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", "print('ok')\n")
        with self.assertRaises(KeyError):
            project_proposals.approve_proposal(self.project["projectId"], proposal["proposalId"], "other", "personal")
        project_proposals.reject_proposal(self.project["projectId"], proposal["proposalId"], "owner", "personal")
        with self.assertRaises(KeyError):
            project_proposals.reject_proposal(self.project["projectId"], proposal["proposalId"], "owner", "personal")

    def test_proposal_audit_records_create_approve_reject_and_stale_events(self):
        first = project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", "print('approved')\\n")
        project_proposals.approve_proposal(self.project["projectId"], first["proposalId"], "owner", "personal")
        second = project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", "print('rejected')\\n")
        project_proposals.reject_proposal(self.project["projectId"], second["proposalId"], "owner", "personal")
        events = project_proposals.list_proposal_events(self.project["projectId"], "owner", "personal")
        self.assertEqual([event["event"] for event in events[:4]], ["rejected", "created", "approved", "created"])
        self.assertTrue(all(event["proposalId"] for event in events))
        with self.assertRaises(KeyError):
            project_proposals.list_proposal_events(self.project["projectId"], "intruder", "personal")

    def test_invalid_path_and_oversized_content_rejected(self):
        with self.assertRaises(KeyError):
            project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "../outside", "bad")
        with self.assertRaises(ValueError):
            project_proposals.create_proposal(self.project["projectId"], "owner", "personal", "main.py", "x" * (project_store.MAX_FILE_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
