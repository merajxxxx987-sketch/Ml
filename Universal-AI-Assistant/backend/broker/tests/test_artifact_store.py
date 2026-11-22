import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from artifact_store import (
    ArtifactAccessDenied, ArtifactNotFound, ArtifactStore,
)


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class ArtifactStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = ArtifactStore(root / "private" / "objects",
                                   root / "private" / "metadata.sqlite3",
                                   max_apk_bytes=4096, max_archive_bytes=4096)

    def tearDown(self):
        self.temp.cleanup()

    def test_ingest_hashes_and_quarantines_apk(self):
        payload = make_zip({"AndroidManifest.xml": b"manifest", "classes.dex": b"dex"})
        item = self.store.ingest(
            actor_id="owner", workspace_id="ws", kind="apk",
            original_name="sample.apk", stream=io.BytesIO(payload),
        )
        self.assertEqual(item.status, "quarantined")
        self.assertEqual(item.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual(item.size_bytes, len(payload))
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(
                artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"
            )

    def test_only_approved_artifact_can_be_opened_by_worker(self):
        payload = make_zip({"AndroidManifest.xml": b"manifest"})
        item = self.store.ingest(
            actor_id="owner", workspace_id="ws", kind="apk",
            original_name="sample.apk", stream=io.BytesIO(payload),
        )
        approved = self.store.set_scan_status(
            artifact_id=item.artifact_id, status="approved"
        )
        self.assertEqual(approved.status, "approved")
        with self.store.open_for_worker(
            artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"
        ) as source:
            self.assertEqual(source.read(), payload)

    def test_rejected_artifact_remains_unavailable(self):
        item = self.store.ingest(
            actor_id="owner", workspace_id="ws", kind="source_archive",
            original_name="source.zip",
            stream=io.BytesIO(make_zip({"main.py": b"print(1)"})),
        )
        self.store.set_scan_status(artifact_id=item.artifact_id, status="rejected")
        with self.assertRaises(ArtifactAccessDenied):
            self.store.open_for_worker(
                artifact_id=item.artifact_id, actor_id="owner", workspace_id="ws"
            )

    def test_other_actor_or_workspace_cannot_read_metadata(self):
        item = self.store.ingest(
            actor_id="owner", workspace_id="ws", kind="source_archive",
            original_name="source.zip",
            stream=io.BytesIO(make_zip({"main.py": b"pass"})),
        )
        with self.assertRaises(ArtifactNotFound):
            self.store.get_metadata(
                artifact_id=item.artifact_id, actor_id="intruder", workspace_id="ws"
            )
        with self.assertRaises(ArtifactNotFound):
            self.store.get_metadata(
                artifact_id=item.artifact_id, actor_id="owner", workspace_id="other-ws"
            )

    def test_rejects_bad_extension_empty_and_non_zip(self):
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="apk",
                              original_name="file.zip", stream=io.BytesIO(b"PK\x03\x04"))
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="empty.zip", stream=io.BytesIO(b""))
        with self.assertRaises(ValueError):
            self.store.ingest(actor_id="o", workspace_id="w", kind="source_archive",
                              original_name="fake.zip", stream=io.BytesIO(b"not a zip"))

    def test_rejects_oversized_stream_and_cleans_temporary_file(self):
        with self.assertRaises(ValueError):
            self.store.ingest(
                actor_id="o", workspace_id="w", kind="source_archive",
                original_name="big.zip",
                stream=io.BytesIO(b"PK\x03\x04" + b"x" * 5000),
            )
        objects = list((Path(self.temp.name) / "private" / "objects").iterdir())
        self.assertEqual(objects, [])

    def test_apk_requires_android_manifest(self):
        with self.assertRaises(ValueError):
            self.store.ingest(
                actor_id="o", workspace_id="w", kind="apk",
                original_name="not-app.apk",
                stream=io.BytesIO(make_zip({"readme.txt": b"not an apk"})),
            )

    def test_filename_is_never_used_as_storage_path(self):
        item = self.store.ingest(
            actor_id="owner", workspace_id="ws", kind="source_archive",
            original_name="../../evil.zip",
            stream=io.BytesIO(make_zip({"a.txt": b"ok"})),
        )
        files = list((Path(self.temp.name) / "private" / "objects").iterdir())
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].name, item.artifact_id + ".zip")


if __name__ == "__main__":
    unittest.main()
