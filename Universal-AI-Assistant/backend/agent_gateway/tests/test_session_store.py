from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import session_store


class OwnerSessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_SESSION_DB_PATH": str(Path(self.temp.name) / "sessions.sqlite3")
        }, clear=True)
        self.env.start()
        self.now = int(time.time())

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_registered_session_is_active_only_for_exact_claims(self):
        session_store.register_session("session-test-123", self.now, self.now + 600)
        self.assertTrue(session_store.is_session_active("session-test-123", self.now, self.now + 600, now=self.now))
        self.assertFalse(session_store.is_session_active("session-test-123", self.now + 1, self.now + 600, now=self.now))
        self.assertFalse(session_store.is_session_active("unknown-session", self.now, self.now + 600, now=self.now))

    def test_revoked_session_is_immediately_inactive(self):
        session_store.register_session("session-test-456", self.now, self.now + 600)
        self.assertTrue(session_store.revoke_session("session-test-456", now=self.now + 1))
        self.assertFalse(session_store.is_session_active("session-test-456", self.now, self.now + 600, now=self.now + 1))
        self.assertFalse(session_store.revoke_session("session-test-456", now=self.now + 2))

    def test_base64url_session_ids_may_begin_with_underscore_or_hyphen(self):
        for token_id in ("_" + "a" * 23, "-" + "b" * 23):
            session_store.register_session(token_id, self.now, self.now + 600)
            self.assertTrue(session_store.is_session_active(token_id, self.now, self.now + 600, now=self.now))

    def test_expired_and_invalid_lifetime_sessions_are_rejected(self):
        with self.assertRaises(ValueError):
            session_store.register_session("session-test-789", self.now, self.now + 3601)
        session_store.register_session("session-expired-1", self.now - 600, self.now - 1)
        self.assertFalse(session_store.is_session_active("session-expired-1", self.now - 600, self.now - 1, now=self.now))


if __name__ == "__main__":
    unittest.main()
