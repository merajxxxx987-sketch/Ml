import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from workspace_acl import ACLDenied, VerifiedPrincipal, WorkspaceACL


def principal(subject, *, expires=None):
    return VerifiedPrincipal(
        subject=subject,
        issuer="https://identity.example.test",
        audience="universal-ai-assistant",
        session_id=f"session-{subject}",
        expires_at=expires or (datetime.now(timezone.utc) + timedelta(hours=1)),
    )


class WorkspaceACLTests(unittest.TestCase):
    def test_in_memory_database_is_rejected_instead_of_silently_losing_state(self):
        with self.assertRaisesRegex(ValueError, "file-backed"):
            WorkspaceACL(":memory:")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.acl = WorkspaceACL(Path(self.temp.name) / "acl.sqlite3")
        self.owner = principal("owner-1")
        self.admin = principal("admin-1")
        self.member = principal("member-1")
        self.acl.create_workspace(self.owner, "workspace-1")
        self.acl.grant_member(self.owner, "workspace-1", "admin-1", "admin")
        self.acl.grant_member(self.owner, "workspace-1", "member-1", "member")

    def tearDown(self):
        self.temp.cleanup()

    def test_acl_database_is_private_to_owner_process(self):
        mode = stat.S_IMODE(os.stat(self.acl.database).st_mode)
        self.assertEqual(mode, 0o600)

    def test_workspace_owner_is_derived_from_verified_subject(self):
        self.assertEqual(self.acl.require_access(self.owner, "workspace-1", "owner"), "owner")

    def test_member_cannot_access_another_workspace_or_admin_functions(self):
        outsider = principal("outsider")
        with self.assertRaises(ACLDenied):
            self.acl.require_access(outsider, "workspace-1")
        with self.assertRaises(ACLDenied):
            self.acl.grant_member(self.member, "workspace-1", "new-user", "member")

    def test_admin_can_add_member_but_cannot_promote_roles(self):
        self.acl.grant_member(self.admin, "workspace-1", "new-member", "member")
        self.assertEqual(self.acl.role_for(principal("new-member"), "workspace-1"), "member")
        with self.assertRaises(ACLDenied):
            self.acl.grant_member(self.admin, "workspace-1", "new-admin", "admin")
        with self.assertRaises(ACLDenied):
            self.acl.grant_member(self.admin, "workspace-1", "new-owner", "owner")

    def test_admin_cannot_revoke_another_admin_or_owner(self):
        with self.assertRaises(ACLDenied):
            self.acl.revoke_member(self.admin, "workspace-1", "owner-1")
        with self.assertRaises(ACLDenied):
            self.acl.revoke_member(self.admin, "workspace-1", "admin-1")

    def test_owner_cannot_be_revoked(self):
        with self.assertRaises(ACLDenied):
            self.acl.revoke_member(self.owner, "workspace-1", "owner-1")

    def test_admin_cannot_demote_another_admin_through_grant(self):
        with self.assertRaises(ACLDenied):
            self.acl.grant_member(self.admin, "workspace-1", "admin-1", "member")

    def test_owner_cannot_demote_owner_through_grant(self):
        second_owner = principal("second-owner")
        self.acl.grant_member(self.owner, "workspace-1", "second-owner", "owner")
        with self.assertRaises(ACLDenied):
            self.acl.grant_member(self.owner, "workspace-1", "second-owner", "member")

    def test_owner_can_revoke_member_and_access_is_immediately_denied(self):
        self.assertTrue(self.acl.revoke_member(self.owner, "workspace-1", "member-1"))
        with self.assertRaises(ACLDenied):
            self.acl.require_access(self.member, "workspace-1")

    def test_expired_session_is_denied(self):
        expired = principal("owner-1", expires=datetime.now(timezone.utc) - timedelta(seconds=1))
        with self.assertRaises(ACLDenied):
            self.acl.require_access(expired, "workspace-1")

    def test_naive_expiry_is_denied(self):
        malformed = VerifiedPrincipal(
            subject="owner-1", issuer="issuer", audience="audience",
            session_id="session", expires_at=datetime.now(),
        )
        with self.assertRaises(ACLDenied):
            self.acl.require_access(malformed, "workspace-1")

    def test_role_lookup_does_not_accept_client_supplied_role(self):
        # Roles are read from SQLite; changing a principal's unrelated data cannot elevate it.
        self.assertEqual(self.acl.role_for(self.member, "workspace-1"), "member")
        with self.assertRaises(ACLDenied):
            self.acl.require_access(self.member, "workspace-1", "admin")


if __name__ == "__main__":
    unittest.main()
