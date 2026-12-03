"""Private, quarantine-first artifact ingestion and scanner attestation primitives."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from urllib.parse import urlsplit

try:
    import boto3
    from botocore.config import Config as BotoConfig
except ImportError:  # S3-compatible storage is optional for local SQLite development.
    boto3 = None
    BotoConfig = None
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Iterator, Literal

try:
    from .audit_log import AuditLog, _PostgresConnection, _postgres_url, psycopg, dict_row
except ImportError:  # Support direct imports in the broker's standalone test runner.
    from audit_log import AuditLog, _PostgresConnection, _postgres_url, psycopg, dict_row

ArtifactKind = Literal["apk", "source_archive"]
ScanResult = Literal["approved", "rejected"]
_SUFFIX = {"apk": ".apk", "source_archive": ".zip"}
_CHUNK = 1024 * 1024
MAX_ARCHIVE_ENTRIES = 20_000
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
MAX_ARCHIVE_PATH_DEPTH = 32


class ArtifactError(Exception):
    pass


class ArtifactNotFound(ArtifactError):
    pass


class ArtifactAccessDenied(ArtifactError):
    pass


class ScanConflict(ArtifactError):
    pass


class InvalidScanAttestation(ArtifactError):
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
    expires_at: str = ""


@dataclass(frozen=True)
class ScanLease:
    artifact_id: str
    scan_job_id: str
    sha256: str
    token: str
    expires_at: str


class ArtifactStore:
    """Never extracts untrusted archives; worker reads require a valid scan attestation."""

    def __init__(self, root: str | Path, database: str | Path, *,
                 max_apk_bytes: int = 512 * 1024 * 1024,
                 max_archive_bytes: int = 1024 * 1024 * 1024,
                 max_expanded_bytes: int = MAX_EXPANDED_BYTES,
                 max_archive_entries: int = MAX_ARCHIVE_ENTRIES,
                 max_compression_ratio: int = MAX_COMPRESSION_RATIO,
                 retention_days: int = 30):
        raw_root = Path(root).expanduser()
        if raw_root.is_symlink():
            raise ValueError("artifact root must not be a symlink")
        self.root = raw_root.resolve()
        self.database = str(database)
        self._postgres = bool(_postgres_url())
        self._s3 = None
        if self._postgres:
            required = ("UAA_OBJECT_STORAGE_BUCKET", "UAA_OBJECT_STORAGE_ACCESS_KEY_ID",
                        "UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY")
            missing = [name for name in required if not os.environ.get(name, "").strip()]
            if missing:
                raise RuntimeError("PostgreSQL artifact metadata requires private object storage configuration")
            if psycopg is None or boto3 is None:
                raise RuntimeError("psycopg and boto3 are required for managed artifact storage")
            self._bucket = os.environ["UAA_OBJECT_STORAGE_BUCKET"].strip()
            endpoint = os.environ.get("UAA_OBJECT_STORAGE_ENDPOINT", "").strip() or None
            if endpoint:
                parsed_endpoint = urlsplit(endpoint)
                if (parsed_endpoint.scheme != "https" or not parsed_endpoint.hostname
                        or parsed_endpoint.username or parsed_endpoint.password
                        or parsed_endpoint.query or parsed_endpoint.fragment):
                    raise RuntimeError("managed object storage endpoint must be a clean HTTPS URL")
            self._s3 = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=os.environ["UAA_OBJECT_STORAGE_ACCESS_KEY_ID"],
                aws_secret_access_key=os.environ["UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY"],
                region_name=os.environ.get("UAA_OBJECT_STORAGE_REGION") or ("auto" if endpoint else "us-east-1"),
                config=BotoConfig(connect_timeout=5, read_timeout=30,
                                  retries={"max_attempts": 2, "mode": "standard"}),
            )
        self.max_apk_bytes = max_apk_bytes
        self.max_archive_bytes = max_archive_bytes
        self.max_expanded_bytes = max_expanded_bytes
        self.max_archive_entries = max_archive_entries
        self.max_compression_ratio = max_compression_ratio
        self.retention_days = retention_days
        if min(max_apk_bytes, max_archive_bytes, max_expanded_bytes,
               max_archive_entries, max_compression_ratio, retention_days) <= 0:
            raise ValueError("artifact limits must be positive")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        if not self._postgres and self.database != ":memory:":
            Path(self.database).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS artifacts (
                    artifact_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL, kind TEXT NOT NULL,
                    original_name TEXT NOT NULL, storage_key TEXT NOT NULL UNIQUE,
                    size_bytes BIGINT NOT NULL, sha256 TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL DEFAULT ''
                )
            """)
            if self._postgres:
                db.execute("ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS expires_at TEXT NOT NULL DEFAULT ''")
            else:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(artifacts)")}
                if "expires_at" not in columns:
                    db.execute("ALTER TABLE artifacts ADD COLUMN expires_at TEXT NOT NULL DEFAULT ''")
            # Backfill legacy rows so upgrading does not silently exempt old objects from retention.
            legacy = db.execute(
                "SELECT artifact_id, created_at FROM artifacts WHERE expires_at=''"
            ).fetchall()
            for row in legacy:
                try:
                    created_at = datetime.fromisoformat(row["created_at"])
                    if created_at.tzinfo is None:
                        created_at = created_at.replace(tzinfo=timezone.utc)
                except (TypeError, ValueError):
                    created_at = datetime.now(timezone.utc)
                expires_at = (created_at + timedelta(days=self.retention_days)).astimezone(timezone.utc).isoformat()
                db.execute("UPDATE artifacts SET expires_at=? WHERE artifact_id=?",
                           (expires_at, row["artifact_id"]))
            db.execute("CREATE INDEX IF NOT EXISTS artifacts_owner_idx ON artifacts(actor_id, workspace_id)")
            db.execute("CREATE INDEX IF NOT EXISTS artifacts_expiry_idx ON artifacts(status, expires_at)")
            AuditLog.ensure_schema(db)
            db.execute("""
                CREATE TABLE IF NOT EXISTS artifact_scans (
                    artifact_id TEXT PRIMARY KEY, scan_job_id TEXT NOT NULL,
                    sha256 TEXT NOT NULL, token_hash TEXT NOT NULL,
                    expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
                    FOREIGN KEY(artifact_id) REFERENCES artifacts(artifact_id)
                )
            """)
        if not self._postgres and self.database != ":memory:":
            os.chmod(self.database, 0o600)

    @contextmanager
    def _connect(self):
        if self._postgres:
            raw = psycopg.connect(_postgres_url(), row_factory=dict_row, connect_timeout=5)
            db = _PostgresConnection(raw)
        else:
            raw = sqlite3.connect(self.database, timeout=10, isolation_level="IMMEDIATE")
            raw.row_factory = sqlite3.Row
            raw.execute("PRAGMA foreign_keys = ON")
            db = raw
        try:
            if self._postgres:
                db.execute("SELECT pg_advisory_xact_lock(hashtext('uaa-artifact-store'))")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _put_object(self, key: str, source: Path) -> None:
        if self._s3 is not None:
            self._s3.upload_file(str(source), self._bucket, key)
            return
        destination = self.root / key
        if destination.parent != self.root:
            raise ArtifactError("artifact storage key is invalid")
        os.replace(source, destination)

    def _delete_object(self, key: str) -> None:
        if self._s3 is not None:
            self._s3.delete_object(Bucket=self._bucket, Key=key)
            return
        if not key or key.startswith("deleted:"):
            return
        path = self.root / key
        if path.parent != self.root or path.is_symlink():
            raise ArtifactError("artifact storage path is invalid")
        path.unlink(missing_ok=True)

    def _open_object(self, key: str) -> BinaryIO:
        if self._s3 is not None:
            handle = tempfile.NamedTemporaryFile(mode="w+b", prefix=".download-", dir=self.root)
            try:
                self._s3.download_fileobj(self._bucket, key, handle)
                handle.flush()
                handle.seek(0)
                return handle
            except Exception:
                handle.close()
                raise ArtifactError("private object storage read failed")
        path = self.root / key
        if path.parent != self.root:
            raise ArtifactError("artifact storage path is invalid")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except OSError as exc:
            raise ArtifactError("artifact storage object cannot be opened safely") from exc
        source = os.fdopen(descriptor, "rb")
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            source.close()
            raise ArtifactError("artifact storage object is not a regular file")
        return source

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

    def _validate_archive(self, path: Path, kind: ArtifactKind) -> None:
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                if not infos or len(infos) > self.max_archive_entries:
                    raise ValueError("archive entry count is outside configured limits")
                expanded = 0
                names: set[str] = set()
                for info in infos:
                    name = info.filename
                    normalized = name.replace("\\", "/")
                    pure = PurePosixPath(normalized)
                    mode = (info.external_attr >> 16) & 0xFFFF
                    file_type = stat.S_IFMT(mode)
                    allowed_file_types = {0, stat.S_IFREG, stat.S_IFDIR}
                    if (not normalized or normalized.startswith("/")
                            or pure.is_absolute() or ".." in pure.parts
                            or len(pure.parts) > MAX_ARCHIVE_PATH_DEPTH
                            or (len(normalized) >= 2 and normalized[1] == ":")
                            or file_type not in allowed_file_types
                            or info.flag_bits & 0x1):
                        raise ValueError("archive contains an unsafe path, special file or encrypted entry")
                    if normalized in names:
                        raise ValueError("archive contains duplicate entry paths")
                    names.add(normalized)
                    expanded += info.file_size
                    if expanded > self.max_expanded_bytes:
                        raise ValueError("archive expanded size exceeds configured limit")
                    if info.file_size and info.compress_size == 0:
                        raise ValueError("archive contains an invalid compression ratio")
                    if info.compress_size and info.file_size / info.compress_size > self.max_compression_ratio:
                        raise ValueError("archive compression ratio exceeds configured limit")
                if kind == "apk" and "AndroidManifest.xml" not in names:
                    raise ValueError("APK is missing AndroidManifest.xml")
        except zipfile.BadZipFile as exc:
            raise ValueError("invalid ZIP/APK container") from exc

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
            self._validate_archive(temp_path, kind)
            created_dt = datetime.now(timezone.utc)
            created = created_dt.isoformat()
            expires = (created_dt + timedelta(days=self.retention_days)).isoformat()
            with self._connect() as db:
                db.execute("""
                    INSERT INTO artifacts(artifact_id, actor_id, workspace_id, kind,
                        original_name, storage_key, size_bytes, sha256, status, created_at, expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """, (artifact_id, actor_id, workspace_id, kind, display_name,
                      storage_key, size, digest.hexdigest(), "quarantined", created, expires))
                AuditLog.append_in_transaction(
                    db, event_type="artifact.ingested", actor_id=actor_id,
                    workspace_id=workspace_id, resource_id=artifact_id,
                    details={"kind": kind, "sha256": digest.hexdigest(),
                             "size_bytes": size, "expires_at": expires})
                self._put_object(storage_key, temp_path)
                temp_path.unlink(missing_ok=True)
                temp_path = None
                stored = True
            return Artifact(artifact_id, actor_id, workspace_id, kind, display_name,
                            size, digest.hexdigest(), "quarantined", created, expires)
        except (zipfile.BadZipFile, OSError) as exc:
            if stored:
                self._delete_object(storage_key)
            raise ArtifactError("artifact validation or storage failed") from exc
        except Exception:
            if stored:
                self._delete_object(storage_key)
            raise
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def get_metadata(self, *, artifact_id: str, actor_id: str,
                     workspace_id: str) -> Artifact:
        self._identity(actor_id, workspace_id)
        with self._connect() as db:
            row = db.execute("""
                SELECT * FROM artifacts WHERE artifact_id=? AND actor_id=? AND workspace_id=?
            """, (artifact_id, actor_id, workspace_id)).fetchone()
        if row is None:
            raise ArtifactNotFound("artifact not found")
        return self._artifact(row)

    @staticmethod
    def _artifact(row: sqlite3.Row, status: str | None = None) -> Artifact:
        return Artifact(row["artifact_id"], row["actor_id"], row["workspace_id"],
                        row["kind"], row["original_name"], row["size_bytes"],
                        row["sha256"], status or row["status"], row["created_at"],
                        row["expires_at"])

    def begin_scan(self, *, artifact_id: str, scan_job_id: str,
                   lease_seconds: int = 300) -> ScanLease:
        if not isinstance(artifact_id, str) or not artifact_id.strip() or len(artifact_id) > 256:
            raise ValueError("valid artifact ID is required")
        if not isinstance(scan_job_id, str) or not scan_job_id.strip() or len(scan_job_id) > 256:
            raise ValueError("trusted scanner job ID is required")
        if not 10 <= lease_seconds <= 1800:
            raise ValueError("scan lease must be between 10 and 1800 seconds")
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        token = secrets.token_urlsafe(32)
        with self._connect() as db:
            artifact = db.execute("SELECT * FROM artifacts WHERE artifact_id=?",
                                  (artifact_id,)).fetchone()
            if artifact is None:
                raise ArtifactNotFound("artifact not found")
            if artifact["status"] != "quarantined":
                raise ScanConflict("only quarantined artifacts can be scanned")
            if not artifact["expires_at"] or artifact["expires_at"] <= now.isoformat():
                raise ScanConflict("expired artifacts cannot be scanned")
            active = db.execute("SELECT * FROM artifact_scans WHERE artifact_id=?",
                                (artifact_id,)).fetchone()
            if active and active["expires_at"] > now.isoformat():
                raise ScanConflict("artifact already has an active scan lease")
            db.execute("DELETE FROM artifact_scans WHERE artifact_id=?", (artifact_id,))
            db.execute("""
                INSERT INTO artifact_scans VALUES(?,?,?,?,?,?)
            """, (artifact_id, scan_job_id, artifact["sha256"],
                  hashlib.sha256(token.encode()).hexdigest(), expires, now.isoformat()))
            AuditLog.append_in_transaction(
                db, event_type="artifact.scan_started", actor_id=artifact["actor_id"],
                workspace_id=artifact["workspace_id"], resource_id=artifact_id,
                details={"scan_job_id": scan_job_id, "sha256": artifact["sha256"],
                         "expires_at": expires})
            return ScanLease(artifact_id, scan_job_id, artifact["sha256"], token, expires)

    def open_for_scanner(self, *, artifact_id: str, scan_job_id: str,
                         token: str) -> BinaryIO:
        """Open exact quarantined bytes only for the matching active scanner lease."""
        if not isinstance(artifact_id, str) or not artifact_id.strip() or len(artifact_id) > 256:
            raise ValueError("valid artifact ID is required")
        if not isinstance(scan_job_id, str) or not scan_job_id.strip() or len(scan_job_id) > 256:
            raise ValueError("trusted scanner job ID is required")
        if not isinstance(token, str) or len(token) < 16 or len(token) > 256:
            raise ValueError("invalid scanner lease token")
        with self._connect() as db:
            artifact = db.execute("SELECT * FROM artifacts WHERE artifact_id=?",
                                  (artifact_id,)).fetchone()
            scan = db.execute("SELECT * FROM artifact_scans WHERE artifact_id=?",
                              (artifact_id,)).fetchone()
            now = datetime.now(timezone.utc).isoformat()
            if artifact is None or scan is None:
                raise InvalidScanAttestation("active scanner lease not found")
            valid = (
                artifact["status"] == "quarantined"
                and artifact["expires_at"] > now
                and scan["expires_at"] > now
                and scan["scan_job_id"] == scan_job_id
                and hmac.compare_digest(
                    scan["token_hash"], hashlib.sha256(token.encode()).hexdigest())
                and hmac.compare_digest(scan["sha256"], artifact["sha256"])
            )
            if not valid:
                raise InvalidScanAttestation("scanner lease or artifact state is invalid")
            storage_key, expected_digest = artifact["storage_key"], artifact["sha256"]
        if not storage_key or storage_key.startswith("deleted:"):
            raise ArtifactAccessDenied("artifact object is no longer available")
        try:
            source = self._open_object(storage_key)
        except Exception as exc:
            raise ArtifactError("quarantined artifact cannot be opened safely") from exc
        digest = hashlib.sha256()
        try:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ArtifactError("artifact storage object is not a regular file")
            for chunk in iter(lambda: source.read(_CHUNK), b""):
                digest.update(chunk)
            if not hmac.compare_digest(digest.hexdigest(), expected_digest):
                raise ArtifactAccessDenied("artifact changed before scanner execution")
            source.seek(0)
            return source
        except Exception:
            source.close()
            raise

    def finish_scan(self, *, artifact_id: str, scan_job_id: str, token: str,
                    scanned_sha256: str, result: ScanResult,
                    scanner_engine: str | None = None,
                    scanner_version: str | None = None) -> Artifact:
        if not isinstance(artifact_id, str) or not artifact_id.strip() or len(artifact_id) > 256:
            raise ValueError("valid artifact ID is required")
        if not isinstance(scan_job_id, str) or not scan_job_id.strip() or len(scan_job_id) > 256:
            raise ValueError("trusted scanner job ID is required")
        if not isinstance(token, str) or len(token) < 16 or len(token) > 256:
            raise ValueError("invalid scanner lease token")
        if not isinstance(result, str) or result not in {"approved", "rejected"}:
            raise ValueError("invalid scanner result")
        if not isinstance(scanned_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", scanned_sha256):
            raise ValueError("scanner must return the exact SHA-256 digest")
        if ((scanner_engine is None) != (scanner_version is None)):
            raise ValueError("scanner engine and version must be supplied together")
        if scanner_engine is not None:
            for value in (scanner_engine, scanner_version):
                if (not isinstance(value, str) or not value.strip() or len(value) > 100
                        or any(ord(char) < 32 for char in value)):
                    raise ValueError("invalid scanner engine identity or version")
        with self._connect() as db:
            artifact = db.execute("SELECT * FROM artifacts WHERE artifact_id=?",
                                  (artifact_id,)).fetchone()
            scan = db.execute("SELECT * FROM artifact_scans WHERE artifact_id=?",
                              (artifact_id,)).fetchone()
            if artifact is None or scan is None:
                raise InvalidScanAttestation("scan attestation not found")
            now = datetime.now(timezone.utc).isoformat()
            valid = (
                artifact["status"] == "quarantined"
                and scan["scan_job_id"] == scan_job_id
                and scan["expires_at"] > now
                and artifact["expires_at"] > now
                and hmac.compare_digest(scan["token_hash"], hashlib.sha256(token.encode()).hexdigest())
                and hmac.compare_digest(scan["sha256"], scanned_sha256)
                and hmac.compare_digest(artifact["sha256"], scanned_sha256)
            )
            if not valid:
                raise InvalidScanAttestation("scan lease, job, expiry or artifact digest is invalid")
            db.execute("UPDATE artifacts SET status=? WHERE artifact_id=?",
                       (result, artifact_id))
            db.execute("DELETE FROM artifact_scans WHERE artifact_id=?", (artifact_id,))
            AuditLog.append_in_transaction(
                db, event_type="artifact.approved" if result == "approved" else "artifact.rejected",
                actor_id=artifact["actor_id"], workspace_id=artifact["workspace_id"],
                resource_id=artifact_id,
                details={
                    "scan_job_id": scan_job_id, "sha256": scanned_sha256,
                    **({"scanner_engine": scanner_engine, "scanner_version": scanner_version}
                       if scanner_engine is not None else {}),
                })
            return self._artifact(artifact, result)

    def abort_scan(self, *, artifact_id: str, scan_job_id: str,
                   token: str, reason: str = "scanner_error") -> bool:
        """Invalidate only the matching scanner lease and record a safe failure event."""
        if not isinstance(reason, str) or not re.fullmatch(r"[a-z0-9_.-]{1,64}", reason):
            raise ValueError("invalid scanner failure reason")
        if not isinstance(token, str) or len(token) < 16 or len(token) > 256:
            raise ValueError("invalid scanner lease token")
        with self._connect() as db:
            artifact = db.execute("SELECT actor_id, workspace_id FROM artifacts WHERE artifact_id=?",
                                  (artifact_id,)).fetchone()
            scan = db.execute("SELECT scan_job_id, token_hash FROM artifact_scans WHERE artifact_id=?",
                              (artifact_id,)).fetchone()
            if artifact is None or scan is None:
                return False
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            if (scan["scan_job_id"] != scan_job_id
                    or not hmac.compare_digest(scan["token_hash"], token_hash)):
                return False
            db.execute("DELETE FROM artifact_scans WHERE artifact_id=?", (artifact_id,))
            AuditLog.append_in_transaction(
                db, event_type="artifact.scan_failed", actor_id=artifact["actor_id"],
                workspace_id=artifact["workspace_id"], resource_id=artifact_id,
                details={"scan_job_id": scan_job_id, "reason": reason})
            return True

    def delete_owned(self, *, artifact_id: str, actor_id: str,
                     workspace_id: str) -> bool:
        """Revoke access immediately, then unlink the private object; metadata remains as a tombstone."""
        self._identity(actor_id, workspace_id)
        with self._connect() as db:
            row = db.execute("""
                SELECT storage_key, status FROM artifacts
                WHERE artifact_id=? AND actor_id=? AND workspace_id=?
            """, (artifact_id, actor_id, workspace_id)).fetchone()
            if row is None:
                raise ArtifactNotFound("artifact not found")
            was_active = row["status"] != "deleted"
            if was_active:
                db.execute("UPDATE artifacts SET status='deleted' WHERE artifact_id=?",
                           (artifact_id,))
                db.execute("DELETE FROM artifact_scans WHERE artifact_id=?", (artifact_id,))
                owner = db.execute("SELECT actor_id, workspace_id FROM artifacts WHERE artifact_id=?",
                                   (artifact_id,)).fetchone()
                AuditLog.append_in_transaction(
                    db, event_type="artifact.deleted", actor_id=owner["actor_id"],
                    workspace_id=owner["workspace_id"], resource_id=artifact_id,
                    details={"reason": "owner_revocation"})
        if row["storage_key"] and not row["storage_key"].startswith("deleted:"):
            self._delete_object(row["storage_key"])
            # A unique tombstone key preserves the schema's UNIQUE constraint.
            # If the process crashes before this update, the original key remains
            # and the trusted scheduler can retry the unlink.
            with self._connect() as db:
                db.execute("UPDATE artifacts SET storage_key='deleted:' || artifact_id WHERE artifact_id=? AND status='deleted'",
                           (artifact_id,))
        return was_active

    def purge_expired(self, *, now: datetime | None = None,
                      limit: int = 100) -> list[str]:
        """Expire artifacts in bounded batches; invoke only from a trusted scheduler."""
        if not 1 <= limit <= 1000:
            raise ValueError("purge limit must be between 1 and 1000")
        cutoff = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        with self._connect() as db:
            # A blank storage_key means the object was already unlinked. Keeping
            # tombstone metadata must not make it reappear in every future batch.
            rows = db.execute("""
                SELECT artifact_id, storage_key FROM artifacts
                WHERE storage_key NOT LIKE 'deleted:%' AND (
                    status = 'deleted' OR (expires_at != '' AND expires_at <= ?)
                )
                ORDER BY expires_at, artifact_id LIMIT ?
            """, (cutoff, limit)).fetchall()
            for row in rows:
                current = db.execute(
                    "SELECT actor_id, workspace_id, status FROM artifacts WHERE artifact_id=?",
                    (row["artifact_id"],)).fetchone()
                if current["status"] != "deleted":
                    db.execute("UPDATE artifacts SET status='deleted' WHERE artifact_id=?",
                               (row["artifact_id"],))
                    AuditLog.append_in_transaction(
                        db, event_type="artifact.expired", actor_id=current["actor_id"],
                        workspace_id=current["workspace_id"], resource_id=row["artifact_id"],
                        details={"reason": "retention_deadline"})
                db.execute("DELETE FROM artifact_scans WHERE artifact_id=?",
                           (row["artifact_id"],))
        deleted: list[str] = []
        for row in rows:
            self._delete_object(row["storage_key"])
            # Idempotent crash recovery: missing files are successful unlinks;
            # only then clear the key so completed tombstones leave the queue.
            with self._connect() as db:
                db.execute(
                    "UPDATE artifacts SET storage_key='deleted:' || artifact_id WHERE artifact_id=? AND status='deleted' AND storage_key=?",
                    (row["artifact_id"], row["storage_key"]))
            deleted.append(row["artifact_id"])
        return deleted


    def list_owned(self, *, actor_id: str, workspace_id: str, limit: int = 50) -> list[Artifact]:
        """List bounded artifact metadata for the exact owner/workspace pair."""
        self._identity(actor_id, workspace_id)
        if not 1 <= limit <= 100:
            raise ValueError("artifact list limit must be between 1 and 100")
        with self._connect() as db:
            rows = db.execute("""
                SELECT * FROM artifacts
                WHERE actor_id=? AND workspace_id=? AND status != 'deleted'
                ORDER BY created_at DESC, artifact_id DESC LIMIT ?
            """, (actor_id, workspace_id, limit)).fetchall()
        return [self._artifact(row) for row in rows]

    def open_for_worker(self, *, artifact_id: str, actor_id: str,
                        workspace_id: str) -> BinaryIO:
        artifact = self.get_metadata(artifact_id=artifact_id, actor_id=actor_id,
                                     workspace_id=workspace_id)
        if artifact.status != "approved":
            raise ArtifactAccessDenied("artifact is quarantined or rejected")
        try:
            expires_at = datetime.fromisoformat(artifact.expires_at)
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            raise ArtifactAccessDenied("artifact has no valid retention deadline")
        if expires_at <= datetime.now(timezone.utc):
            raise ArtifactAccessDenied("artifact retention period has expired")
        with self._connect() as db:
            row = db.execute("SELECT storage_key FROM artifacts WHERE artifact_id=?",
                             (artifact_id,)).fetchone()
        try:
            source = self._open_object(row["storage_key"])
        except Exception as exc:
            raise ArtifactError("artifact storage path cannot be opened safely") from exc
        digest = hashlib.sha256()
        try:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ArtifactError("artifact storage object is not a regular file")
            for chunk in iter(lambda: source.read(_CHUNK), b""):
                digest.update(chunk)
            if not hmac.compare_digest(digest.hexdigest(), artifact.sha256):
                raise ArtifactAccessDenied("artifact changed after scanner approval")
            source.seek(0)
            return source
        except Exception:
            source.close()
            raise
