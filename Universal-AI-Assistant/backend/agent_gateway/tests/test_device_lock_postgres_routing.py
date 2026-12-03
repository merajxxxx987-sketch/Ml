from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import device_lock_auth


class _FakeConnection:
    def __init__(self):
        self.calls = []
        self.closed = False

    def execute(self, sql, parameters=()):
        self.calls.append((sql, parameters))
        return self

    def close(self):
        self.closed = True

    def commit(self):
        self.calls.append(("COMMIT", ()))

    def rollback(self):
        self.calls.append(("ROLLBACK", ()))


class DeviceLockPostgresRoutingTests(unittest.TestCase):
    def test_connect_selects_postgres_backend_when_url_is_configured(self):
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://example"}, clear=True):
            sentinel = object()
            with patch.object(device_lock_auth, "_postgres_connect", return_value=sentinel) as factory:
                self.assertIs(device_lock_auth._connect(), sentinel)
                factory.assert_called_once_with()

    def test_adapter_translates_sqlite_transaction_to_serialized_postgres_transaction(self):
        fake = _FakeConnection()
        adapter = device_lock_auth._PostgresDeviceLockConnection(fake)
        adapter.execute("BEGIN IMMEDIATE")
        adapter.execute("SELECT * FROM device_lock_devices WHERE device_id=?", ("a" * 32,))
        adapter.commit()
        adapter.close()
        self.assertEqual(fake.calls[0], ("BEGIN", ()))
        self.assertIn("pg_advisory_xact_lock", fake.calls[1][0])
        self.assertEqual(fake.calls[2], ("SELECT * FROM device_lock_devices WHERE device_id=%s", ("a" * 32,)))
        self.assertEqual(fake.calls[3], ("COMMIT", ()))
        self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
