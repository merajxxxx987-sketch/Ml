from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import session_store


class PersistentUnlockLimitTests(unittest.TestCase):
    def test_attempts_are_shared_between_connections_and_expire(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"UAA_SESSION_DB_PATH": str(Path(directory) / "sessions.sqlite3")}, clear=True):
                for _ in range(5):
                    self.assertTrue(session_store.record_unlock_attempt("198.51.100.7", now=1000))
                # Each call opens a new SQLite connection; the sixth attempt is still blocked.
                self.assertFalse(session_store.record_unlock_attempt("198.51.100.7", now=1000))
                self.assertTrue(session_store.record_unlock_attempt("198.51.100.7", now=1901))
                session_store.clear_unlock_attempts("198.51.100.7")
                self.assertTrue(session_store.record_unlock_attempt("198.51.100.7", now=1901))

    def test_clients_have_independent_buckets(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"UAA_SESSION_DB_PATH": str(Path(directory) / "sessions.sqlite3")}, clear=True):
                for _ in range(5):
                    self.assertTrue(session_store.record_unlock_attempt("client-a", now=2000))
                self.assertFalse(session_store.record_unlock_attempt("client-a", now=2000))
                self.assertTrue(session_store.record_unlock_attempt("client-b", now=2000))


if __name__ == "__main__":
    unittest.main()
