import os
import unittest
import uuid
from contextlib import contextmanager
from unittest import skipUnless

try:
    import psycopg
    from psycopg.rows import dict_row
    from audit_log import _PostgresConnection
except ImportError:
    psycopg = None
    dict_row = None
    _PostgresConnection = None

from retention_scheduler import RetentionScheduler


POSTGRES_URL = os.environ.get("UAA_TEST_POSTGRES_URL", "")


@skipUnless(POSTGRES_URL and psycopg is not None, "requires disposable PostgreSQL CI service")
class RetentionSchedulerPostgresTests(unittest.TestCase):
    def setUp(self):
        self.schema = "retention_test_" + uuid.uuid4().hex
        with psycopg.connect(POSTGRES_URL, connect_timeout=5) as db:
            db.execute(f'CREATE SCHEMA "{self.schema}"')

        class Store:
            @contextmanager
            def _connect(inner_self):
                raw = psycopg.connect(POSTGRES_URL, row_factory=dict_row, connect_timeout=5)
                raw.execute(f'SET search_path TO "{self.schema}"')
                connection = _PostgresConnection(raw)
                try:
                    yield connection
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                finally:
                    connection.close()

        self.store = Store()
        self.first = RetentionScheduler(self.store, lease_seconds=30)
        self.second = RetentionScheduler(self.store, lease_seconds=30)

    def tearDown(self):
        with psycopg.connect(POSTGRES_URL, connect_timeout=5) as db:
            db.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')

    def test_two_independent_connections_cannot_acquire_same_live_lease(self):
        self.assertTrue(self.first._acquire("first-owner"))
        self.assertFalse(self.second._acquire("second-owner"))
        self.assertTrue(self.first._renew("first-owner"))
        self.first._release("first-owner")
        self.assertTrue(self.second._acquire("second-owner"))
        self.second._release("second-owner")

    def test_expired_lease_can_be_recovered_by_another_instance(self):
        self.assertTrue(self.first._acquire("stale-owner"))
        with self.store._connect() as db:
            db.execute(
                "UPDATE artifact_retention_lock SET lease_until=? WHERE singleton=1",
                ("2000-01-01T00:00:00+00:00",),
            )
        self.assertTrue(self.second._acquire("recovered-owner"))
        self.assertFalse(self.first._renew("stale-owner"))


if __name__ == "__main__":
    unittest.main()
