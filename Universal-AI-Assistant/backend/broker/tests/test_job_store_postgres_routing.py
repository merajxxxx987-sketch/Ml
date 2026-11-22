import os
import unittest
from unittest.mock import patch

from job_store import JobStore


class JobStorePostgresRoutingTests(unittest.TestCase):
    def test_configured_postgres_fails_closed_when_driver_is_missing(self):
        with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://invalid.invalid/uaa"}):
            with patch("job_store.psycopg", None):
                with self.assertRaisesRegex(RuntimeError, "psycopg is required"):
                    JobStore(":memory:")


if __name__ == "__main__":
    unittest.main()
