"""Private, quarantine-first artifact ingestion; trusted-backend library only."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterator, Literal

ArtifactKind = Literal["apk", "source_archive"]
_SUFFIX = {"apk": ".apk", "source_archive": ".zip"}
_CHUNK = 1024 * 1024


class ArtifactError(Exception):
    pass


class ArtifactNotFound(ArtifactError):
    pass


class ArtifactAccessDenied(ArtifactError):
    pass


@dataclass(frozen=True)
class Artifact:
    artifact_id: str
    actor_id: str
    workspace_id: str
    kind: str
    original_name: str
    size_bytes: int
    sha256: str
    status: str
    created_at: str


class ArtifactStore:
    """Never extracts uploaded archives; worker access is blocked until scanner approval."""

    def __init__(self, root: str | Path, database: str | Path, *,
                 max_apk_bytes: int = 512 * 1024 * 1024,
                 max_archive_bytes: int = 1024 * 1024 * 1024):
        raw_root = Path(root).expanduser()
        if raw_root.is_symlink():
            raise ValueError("artifact root must not be a symlink")
        self.root = raw_root.resolve()
        self.database = str(database)
        self.max_apk_bytes = max_apk_bytes
        self.max_archive_bytes = max_archive_bytes
        if min(max_apk_bytes, max_archive_bytes) <= 0:
            raise ValueError("artifact size limits must be positive")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS artifacts (
                    artifact_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL, kind TEXT NOT NULL,
                    original_name TEXT NOT NULL, storage_key TEXT NOT NULL UNIQUE,
                    size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS artifacts_owner_idx ON artifacts(actor_id, workspace_id)")
        if self.database != ":memory:":
            os.chmod(self.database, 0o600)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database, timeout=10, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _identity(actor_id: str, workspace_id: str) -> None:
        if not all(isinstance(v, str) and v.strip() and len(v) <= 256
                   for v in (actor_id, workspace_id)):
            raise ValueError("trusted actor and workspace IDs are required")

    @staticmethod
    def _display_name(name: str, kind: str) -> str:
        if not isinstance(name, str) or len(name) > 255 or "\x00" in name:
            raise ValueError("invalid filename")
        leaf = name.replace("\\", "/").split("/")[-1].strip()
        if leaf in {"", ".", ".."} or Path(leaf).suffix.lower() != _SUFFIX[kind]:
            raise ValueError("filename extension does not match artifact kind")
        return re.sub(r"[^A-Za-z0-9._ -]", "_", leaf)[:120]

    def ingest(self, *, actor_id: str, workspace_id: str, kind: ArtifactKind,
               original_name: str, stream: BinaryIO) -> Artifact:
        self._identity(actor_id, workspace_id)
        if kind not in _SUFFIX or not hasattr(stream, "read"):
            raise ValueError("unsupported artifact kind or invalid stream")
        display_name = self._display_name(original_name, kind)
        limit = self.max_apk_bytes if kind == "apk" else self.max_archive_bytes
        artifact_id = str(uuid.uuid4())
        storage_key = artifact_id + _SUFFIX[kind]
        final_path = self.root / storage_key
        temp_path: Path | None = None
        stored = False
        digest = hashlib.sha256()
        size = 0
        prefix = b""
        try:
            fd, temp_name = tempfile.mkstemp(prefix=".upload-", dir=self.root)
            temp_path = Path(temp_name)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as output:
                while True:
                    chunk = stream.read(_CHUNK)
                    if not chunk:
                        break
                    if not isinstance(chunk, (bytes, bytearray)):
                        raise ValueError("upload stream must return bytes")
                    size += len(chunk)
                    if size > limit:
                        raise ValueError("artifact exceeds configured size limit")
                    if len(prefix) < 8:
                        prefix += bytes(chunk[:8 - len(prefix)])
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            if not size or prefix[:4] != b"PK\x03\x04":
                raise ValueError("empty or invalid ZIP/APK container")
            if kind == "apk":
                with zipfile.ZipFile(temp_path) as archive:
                    if "AndroidManifest.xml" not in archive.namelist():
                        raise ValueError("APK is missing AndroidManifest.xml")
            created = datetime.now(timezone.utc).isoformat()
            with self._connect() as db:
                db.execute("""
                    INSERT INTO artifacts VALUES(?,?,?,?,?,?,?,?,?,?)
                """, (artifact_id, actor_id, workspace_id, kind, display_name,
                      storage_key, size, digest.hexdigest(), "quarantined", created))
                os.replace(temp_path, final_path)
                temp_path = None
                stored = True
            return Artifact(artifact_id, actor_id, workspace_id, kind, display_name,
                            size, digest.hexdigest(), "quarantined", created)
        except (zipfile.BadZipFile, OSError) as exc:
            if stored:
                try:
                    final_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise ArtifactError("artifact validation or storage failed") from exc
        except Exception:
            if stored:
                try:
                    final_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def get_metadata(self, *, artifact_id: str, actor_id: str,
                     workspace_id: str) -> Artifact:
        self._identity(actor_id, workspace_id)
        with self._connect() as db:
            row = db.execute("""
                SELECT * FROM artifacts WHERE artifact_id=? AND actor_id=? AND workspace_id=?
            """, (artifact_id, actor_id, workspace_id)).fetchone()
        if row is None:
            raise ArtifactNotFound("artifact not found")
        return Artifact(row["artifact_id"], row["actor_id"], row["workspace_id"],
                        row["kind"], row["original_name"], row["size_bytes"],
                        row["sha256"], row["status"], row["created_at"])

    def set_scan_status(self, *, artifact_id: str,
                        status: Literal["approved", "rejected"]) -> Artifact:
        # Trusted scanner integration only; never expose this as a client-facing operation.
        if status not in {"approved", "rejected"}:
            raise ValueError("invalid scan status")
        with self._connect() as db:
            row = db.execute("SELECT * FROM artifacts WHERE artifact_id=?",
                             (artifact_id,)).fetchone()
            if row is None:
                raise ArtifactNotFound("artifact not found")
            db.execute("UPDATE artifacts SET status=? WHERE artifact_id=?",
                       (status, artifact_id))
        return Artifact(row["artifact_id"], row["actor_id"], row["workspace_id"],
                        row["kind"], row["original_name"], row["size_bytes"],
                        row["sha256"], status, row["created_at"])

    def open_for_worker(self, *, artifact_id: str, actor_id: str,
                        workspace_id: str) -> BinaryIO:
        artifact = self.get_metadata(artifact_id=artifact_id, actor_id=actor_id,
                                     workspace_id=workspace_id)
        if artifact.status != "approved":
            raise ArtifactAccessDenied("artifact is quarantined or rejected")
        with self._connect() as db:
            row = db.execute("SELECT storage_key FROM artifacts WHERE artifact_id=?",
                             (artifact_id,)).fetchone()
        path = self.root / row["storage_key"]
        if path.parent != self.root or path.is_symlink() or not path.is_file():
            raise ArtifactError("artifact storage path is invalid")
        return path.open("rb")
