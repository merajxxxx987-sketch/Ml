import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artifact_store import ArtifactStore


class ManagedArtifactStoreConfigTests(unittest.TestCase):
    def test_postgres_metadata_requires_private_object_storage_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {"UAA_DATABASE_URL": "postgresql://db.invalid/uaa"}, clear=False):
                for key in (
                    "UAA_OBJECT_STORAGE_BUCKET",
                    "UAA_OBJECT_STORAGE_ACCESS_KEY_ID",
                    "UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY",
                ):
                    os.environ.pop(key, None)
                with self.assertRaisesRegex(RuntimeError, "private object storage configuration"):
                    ArtifactStore(Path(temp) / "objects", ":memory:")

    def test_managed_object_storage_rejects_insecure_endpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = {
                "UAA_DATABASE_URL": "postgresql://db.invalid/uaa",
                "UAA_OBJECT_STORAGE_BUCKET": "private-artifacts",
                "UAA_OBJECT_STORAGE_ACCESS_KEY_ID": "test-access",
                "UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY": "test-secret",
                "UAA_OBJECT_STORAGE_ENDPOINT": "http://storage.invalid",
            }
            with patch.dict(os.environ, settings, clear=False):
                with self.assertRaisesRegex(RuntimeError, "HTTPS URL"):
                    ArtifactStore(Path(temp) / "objects", ":memory:")

    def test_sqlite_mode_remains_local_and_does_not_require_s3(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("UAA_DATABASE_URL", None)
                os.environ.pop("UAA_OBJECT_STORAGE_BUCKET", None)
                store = ArtifactStore(Path(temp) / "objects", Path(temp) / "metadata.sqlite3")
                self.assertFalse(store._postgres)
                self.assertIsNone(store._s3)


if __name__ == "__main__":
    unittest.main()
