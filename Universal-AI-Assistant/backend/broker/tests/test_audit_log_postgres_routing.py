import os
import unittest
from unittest.mock import patch

from audit_log import AuditLog


class AuditLogPostgresRoutingTests(unittest.TestCase):
    def test_configured_postgres_fails_closed_when_driver_is_missing(self):
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://invalid.invalid/uaa"}):
            with patch("audit_log.psycopg", None):
                with self.assertRaisesRegex(RuntimeError, "psycopg is required"):
                    AuditLog(":memory:")


if __name__ == "__main__":
    unittest.main()
