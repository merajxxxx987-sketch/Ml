from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import session_store


class PostgresSessionStoreRoutingTests(unittest.TestCase):
    def test_postgres_backend_is_selected_and_validated(self):
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://test:secret@localhost/uaa"}, clear=True):
            with patch.object(session_store, "_postgres_register_session") as register:
                session_store.register_session("abcdefghijklmnopqrstuvwx", 100, 200)
                register.assert_called_once_with("abcdefghijklmnopqrstuvwx", 100, 200)

            with patch.object(session_store, "_postgres_record_unlock_attempt", return_value=True) as record:
                self.assertTrue(session_store.record_unlock_attempt("client-a", now=150))
                record.assert_called_once_with("client-a", 5, 900, 150)

            with patch.object(session_store, "_postgres_clear_unlock_attempts") as clear:
                session_store.clear_unlock_attempts("client-a")
                clear.assert_called_once_with("client-a")

            with patch.object(session_store, "_postgres_is_session_active", return_value=True) as active:
                self.assertTrue(session_store.is_session_active("abcdefghijklmnopqrstuvwx", 100, 200, now=150))
                active.assert_called_once_with("abcdefghijklmnopqrstuvwx", 100, 200, 150)

            with patch.object(session_store, "_postgres_revoke_session", return_value=True) as revoke:
                self.assertTrue(session_store.revoke_session("abcdefghijklmnopqrstuvwx", now=150))
                revoke.assert_called_once_with("abcdefghijklmnopqrstuvwx", 150)

    def test_postgres_path_still_rejects_invalid_inputs(self):
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://test:secret@localhost/uaa"}, clear=True):
            with self.assertRaises(ValueError):
                session_store.register_session("bad", 100, 200)
            with self.assertRaises(ValueError):
                session_store.clear_unlock_attempts("")


if __name__ == "__main__":
    unittest.main()
