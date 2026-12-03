"""Durable broker consumer for approved artifact jobs.

Run as a private sidecar with the artifact database/storage and worker workspace
mounted read/write. The worker API itself must remain on a private network.
Source archives require a trusted source-scanner policy, safe extraction, and a
dedicated specialist worker endpoint.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import tempfile
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path
from urllib.parse import urlparse

import httpx

try:
    from .artifact_store import ArtifactAccessDenied, ArtifactError, ArtifactNotFound, ArtifactStore
    from .job_store import BrokerError, JobStore, Lease
except ImportError:  # pragma: no cover - standalone broker execution
    from artifact_store import ArtifactAccessDenied, ArtifactError, ArtifactNotFound, ArtifactStore
    from job_store import BrokerError, JobStore, Lease


APK_OPERATIONS = frozenset({"apk.inspect", "apk.decompile", "apk.decode_resources"})
SOURCE_OPERATIONS = frozenset({"source.semgrep", "secrets.gitleaks", "filesystem.trivy"})
WORKER_RESULT_LIMIT = 1_000_000


class ConsumerError(Exception):
    """A bounded, non-sensitive worker-consumer failure."""


def _validate_worker_endpoint(base_url: str, token: str) -> str:
    if not isinstance(token, str) or len(token) < 32:
        raise ConsumerError("worker_auth_not_configured")
    try:
        parsed = urlparse(base_url)
        local = parsed.hostname in {"localhost", "127.0.0.1"}
        valid = (
            parsed.scheme == "https" or (local and parsed.scheme == "http")
        ) and bool(parsed.hostname) and not parsed.username and not parsed.password \
            and not parsed.query and not parsed.fragment and parsed.path in ("", "/") \
            and ((local and parsed.port in (None, 80, 8080)) or
                 (not local and parsed.port in (None, 443)))
    except ValueError:
        valid = False
    if not valid:
        raise ConsumerError("worker_endpoint_invalid")
    return base_url.rstrip("/")


def _workspace_root(root: Path, *, create: bool) -> Path:
    raw = Path(os.path.abspath(os.fspath(root)))
    # Reject symlinks in every existing path component, not only the final directory.
    for component in (raw, *raw.parents):
        if component.is_symlink():
            raise ConsumerError("workspace_root_symlink")
    if create:
        raw.mkdir(parents=True, exist_ok=True)
    if not raw.exists() or not raw.is_dir():
        raise ConsumerError("workspace_root_invalid")
    resolved = raw.resolve()
    if resolved != raw:
        raise ConsumerError("workspace_root_changed")
    return resolved


def _prepare_workspace(root: Path, job_id: str) -> Path:
    try:
        normalized = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ConsumerError("invalid_job_id") from exc
    resolved_root = _workspace_root(root, create=True)
    target = resolved_root / normalized
    if target.is_symlink():
        raise ConsumerError("job_workspace_symlink")
    if target.exists():
        # The job ID is broker-generated. Never follow a symlink while cleaning a retry.
        shutil.rmtree(target)
    target.mkdir(mode=0o2770)
    os.chmod(target, 0o2770)
    return target


def _cleanup_workspace(root: Path, job_id: str) -> None:
    try:
        normalized = str(uuid.UUID(job_id))
        resolved_root = _workspace_root(root, create=False)
        target = resolved_root / normalized
        if target.is_symlink():
            return
        if target.exists():
            shutil.rmtree(target)
    except (ConsumerError, OSError, ValueError):
        # Cleanup must never follow an unexpected path or mask the job's terminal state.
        return


class DurableWorkerConsumer:
    def __init__(
        self,
        *,
        jobs: JobStore,
        artifacts: ArtifactStore,
        worker_url: str,
        worker_token: str,
        workspace_root: str | Path,
        worker_id: str,
        reverse_worker_url: str = "",
        reverse_worker_token: str = "",
        source_worker_url: str = "",
        source_worker_token: str = "",
        lease_seconds: int = 90,
        heartbeat_interval: float = 20.0,
        request_timeout: float = 310.0,
    ) -> None:
        self.jobs = jobs
        self.artifacts = artifacts
        self.worker_url = _validate_worker_endpoint(worker_url, worker_token)
        self.worker_token = worker_token
        self.reverse_worker_url = _validate_worker_endpoint(reverse_worker_url, reverse_worker_token) if reverse_worker_url or reverse_worker_token else ""
        self.reverse_worker_token = reverse_worker_token
        self.source_worker_url = _validate_worker_endpoint(source_worker_url, source_worker_token) if source_worker_url or source_worker_token else ""
        self.source_worker_token = source_worker_token
        self.workspace_root = Path(workspace_root)
        if not worker_id or len(worker_id) > 128:
            raise ValueError("worker_id is required")
        if not 5 <= lease_seconds <= 600:
            raise ValueError("lease_seconds must be between 5 and 600")
        if heartbeat_interval <= 0 or heartbeat_interval >= lease_seconds:
            raise ValueError("heartbeat_interval must be positive and shorter than the lease")
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.heartbeat_interval = heartbeat_interval
        self.request_timeout = request_timeout

    def _stage_approved_apk(self, lease: Lease) -> str:
        job = lease.job
        if job.operation not in APK_OPERATIONS:
            raise ConsumerError("source_archive_worker_path_not_enabled")
        artifact = self.artifacts.get_metadata(
            artifact_id=job.artifact_id,
            actor_id=job.actor_id,
            workspace_id=job.workspace_id,
        )
        if artifact.kind != "apk" or artifact.status != "approved":
            raise ArtifactAccessDenied("artifact is not an approved APK")
        if not hmac.compare_digest(artifact.sha256.lower(), job.input_sha256.lower()):
            raise ArtifactAccessDenied("job input digest does not match approved artifact")
        if artifact.size_bytes <= 0 or artifact.size_bytes > self.artifacts.max_apk_bytes:
            raise ConsumerError("artifact_size_out_of_bounds")

        job_dir = _prepare_workspace(self.workspace_root, job.job_id)
        destination = job_dir / "input.apk"
        digest = hashlib.sha256()
        total = 0
        try:
            with self.artifacts.open_for_worker(
                artifact_id=job.artifact_id,
                actor_id=job.actor_id,
                workspace_id=job.workspace_id,
            ) as source, destination.open("xb") as target:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > artifact.size_bytes or total > self.artifacts.max_apk_bytes:
                        raise ConsumerError("artifact_size_changed_during_staging")
                    digest.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            if total != artifact.size_bytes or not hmac.compare_digest(
                digest.hexdigest(), job.input_sha256.lower()
            ):
                raise ArtifactAccessDenied("staged artifact digest mismatch")
        except (ArtifactError, ArtifactNotFound, ConsumerError, OSError, ValueError):
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise ConsumerError("apk_staging_failed") from exc
        return "input.apk"

    def _ingest_reverse_output(self, lease: Lease, result: dict) -> dict:
        """Package trusted-tool output without following links; ingest it quarantined."""
        job = lease.job
        expected = "jadx-output" if job.operation == "apk.decompile" else "apktool-output"
        if job.operation not in {"apk.decompile", "apk.decode_resources"}:
            raise ConsumerError("reverse_output_operation_invalid")
        if result.get("output_directory") != expected:
            raise ConsumerError("reverse_output_directory_invalid")

        job_dir = _workspace_root(self.workspace_root, create=False) / str(uuid.UUID(job.job_id))
        output_dir = job_dir / expected
        if output_dir.is_symlink() or not output_dir.is_dir():
            raise ConsumerError("reverse_output_directory_missing")
        resolved = output_dir.resolve()
        if resolved.parent != job_dir or resolved != output_dir:
            raise ConsumerError("reverse_output_directory_unsafe")

        files: list[tuple[Path, str, int, int]] = []
        total_bytes = 0
        for current, directories, filenames in os.walk(output_dir, topdown=True, followlinks=False):
            current_path = Path(current)
            safe_directories = []
            for name in directories:
                child = current_path / name
                info = child.lstat()
                if not stat.S_ISDIR(info.st_mode):
                    raise ConsumerError("reverse_output_special_file")
                safe_directories.append(name)
            directories[:] = safe_directories
            for name in filenames:
                source = current_path / name
                info = source.lstat()
                if not stat.S_ISREG(info.st_mode):
                    raise ConsumerError("reverse_output_special_file")
                relative = source.relative_to(output_dir).as_posix()
                if (not relative or relative.startswith("/") or "\\" in relative
                        or any(part in {"", ".", ".."} for part in relative.split("/"))
                        or len(relative) > 1024):
                    raise ConsumerError("reverse_output_path_invalid")
                total_bytes += info.st_size
                if total_bytes > self.artifacts.max_expanded_bytes:
                    raise ConsumerError("reverse_output_expanded_size_limit")
                files.append((source, relative, info.st_size, info.st_ino))
                if len(files) > min(self.artifacts.max_archive_entries, 100_000):
                    raise ConsumerError("reverse_output_file_count_limit")
        if not files or len(files) != result.get("output_file_count"):
            raise ConsumerError("reverse_output_file_count_mismatch")

        archive_name = expected + ".zip"
        fd, archive_path_raw = tempfile.mkstemp(prefix=".uaa-output-", suffix=".zip", dir=job_dir)
        archive_path = Path(archive_path_raw)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w+b") as archive_file:
                with zipfile.ZipFile(archive_file, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for source, relative, expected_size, expected_inode in files:
                        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                        descriptor = os.open(source, flags)
                        with os.fdopen(descriptor, "rb") as input_file:
                            current = os.fstat(input_file.fileno())
                            if (not stat.S_ISREG(current.st_mode) or current.st_ino != expected_inode
                                    or current.st_size != expected_size):
                                raise ConsumerError("reverse_output_changed_during_packaging")
                            info = zipfile.ZipInfo(relative)
                            info.create_system = 3
                            info.external_attr = (stat.S_IFREG | 0o600) << 16
                            info.compress_type = zipfile.ZIP_DEFLATED
                            written = 0
                            with archive.open(info, "w") as output_file:
                                while True:
                                    chunk = input_file.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    written += len(chunk)
                                    if written > expected_size:
                                        raise ConsumerError("reverse_output_changed_during_packaging")
                                    output_file.write(chunk)
                            if written != expected_size:
                                raise ConsumerError("reverse_output_changed_during_packaging")
                archive_file.flush()
                os.fsync(archive_file.fileno())
            archive_size = archive_path.stat().st_size
            if archive_size <= 0 or archive_size > self.artifacts.max_archive_bytes:
                raise ConsumerError("reverse_output_archive_size_limit")
            with archive_path.open("rb") as stream:
                artifact = self.artifacts.ingest(
                    actor_id=job.actor_id,
                    workspace_id=job.workspace_id,
                    kind="source_archive",
                    original_name=archive_name,
                    stream=stream,
                )
            if artifact.status != "quarantined":
                raise ConsumerError("reverse_output_not_quarantined")
            return {
                "artifact_id": artifact.artifact_id,
                "kind": artifact.kind,
                "name": artifact.original_name,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
                "status": artifact.status,
            }
        finally:
            archive_path.unlink(missing_ok=True)

    def _worker_endpoint_for_operation(self, operation: str) -> tuple[str, str]:
        if operation == "apk.inspect":
            return self.worker_url, self.worker_token
        if operation in {"apk.decompile", "apk.decode_resources"}:
            if not self.reverse_worker_url:
                raise ConsumerError("reverse_engineering_worker_not_configured")
            return self.reverse_worker_url, self.reverse_worker_token
        if operation in SOURCE_OPERATIONS:
            if not self.source_worker_url:
                raise ConsumerError("source_scanner_worker_not_configured")
            return self.source_worker_url, self.source_worker_token
        raise ConsumerError("unsupported_worker_operation")

    def _stage_approved_source_archive(self, lease: Lease) -> str:
        job = lease.job
        if job.operation not in SOURCE_OPERATIONS:
            raise ConsumerError("unsupported_source_operation")
        artifact = self.artifacts.get_metadata(
            artifact_id=job.artifact_id,
            actor_id=job.actor_id,
            workspace_id=job.workspace_id,
        )
        if artifact.kind != "source_archive" or artifact.status != "approved":
            raise ArtifactAccessDenied("artifact is not an approved source archive")
        if not hmac.compare_digest(artifact.sha256.lower(), job.input_sha256.lower()):
            raise ArtifactAccessDenied("job input digest does not match approved source archive")
        if artifact.size_bytes <= 0 or artifact.size_bytes > self.artifacts.max_archive_bytes:
            raise ConsumerError("source_archive_size_out_of_bounds")
        source_worker_url, source_worker_token = self._worker_endpoint_for_operation(job.operation)
        job_dir = _prepare_workspace(self.workspace_root, job.job_id)
        try:
            from source_archive_scanner import SourceArchiveScannerBackend
            extractor = SourceArchiveScannerBackend(
                workspace_root=self.workspace_root,
                worker_url=source_worker_url,
                worker_token=source_worker_token,
                verdict_policy=lambda _summary: "rejected",
                max_entries=self.artifacts.max_archive_entries,
                max_expanded_bytes=self.artifacts.max_expanded_bytes,
                max_compression_ratio=self.artifacts.max_compression_ratio,
            )
            with self.artifacts.open_for_worker(
                artifact_id=job.artifact_id,
                actor_id=job.actor_id,
                workspace_id=job.workspace_id,
            ) as source:
                measured = extractor._extract_validated(source, job_dir / "source")
            if not hmac.compare_digest(measured, job.input_sha256.lower()):
                raise ArtifactAccessDenied("staged source archive digest mismatch")
        except (ArtifactError, ArtifactNotFound, ConsumerError, OSError, ValueError):
            _cleanup_workspace(self.workspace_root, job.job_id)
            raise
        except Exception as exc:
            _cleanup_workspace(self.workspace_root, job.job_id)
            raise ConsumerError("source_archive_staging_failed") from exc
        return "source"

    def _stage_with_heartbeat(self, lease: Lease) -> str:
        """Keep the broker lease alive while large approved artifacts are staged."""
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self._stage_approved_artifact, lease)
            while True:
                try:
                    return future.result(timeout=self.heartbeat_interval)
                except FutureTimeout:
                    if self._job_is_cancelled(lease):
                        # No worker has been dispatched yet; let staging finish and
                        # the caller's finally block safely remove the private workspace.
                        return future.result()
                    self.jobs.renew_lease(
                        job_id=lease.job.job_id, worker_id=lease.worker_id,
                        lease_token=lease.lease_token, lease_seconds=self.lease_seconds,
                    )

    def _stage_approved_artifact(self, lease: Lease) -> str:
        if lease.job.operation in APK_OPERATIONS:
            return self._stage_approved_apk(lease)
        if lease.job.operation in SOURCE_OPERATIONS:
            return self._stage_approved_source_archive(lease)
        raise ConsumerError("unsupported_artifact_operation")

    def _invoke_worker(self, job_id: str, operation: str, input_path: str) -> dict:
        worker_url, worker_token = self._worker_endpoint_for_operation(operation)
        body = {"job_id": job_id, "operation": operation, "input_path": input_path}
        try:
            with httpx.Client(
                timeout=httpx.Timeout(self.request_timeout, connect=5.0),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                with client.stream(
                    "POST", worker_url + "/v1/jobs",
                    headers={"Authorization": "Bearer " + worker_token, "Accept": "application/json"},
                    json=body,
                ) as response:
                    chunks = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunks) + len(chunk) > WORKER_RESULT_LIMIT:
                            raise ConsumerError("worker_result_too_large")
                        chunks.extend(chunk)
                    response.raise_for_status()
                    payload = json.loads(chunks)
        except (httpx.HTTPError, ValueError) as exc:
            raise ConsumerError("worker_request_failed") from exc
        return self._validate_worker_payload(payload, job_id, operation)

    def _relay_cancel(self, job_id: str, operation: str) -> None:
        worker_url, worker_token = self._worker_endpoint_for_operation(operation)
        with httpx.Client(
            timeout=httpx.Timeout(10.0, connect=4.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            with client.stream(
                "POST", worker_url + "/v1/jobs/" + job_id + "/cancel",
                headers={"Authorization": "Bearer " + worker_token, "Accept": "application/json"},
            ) as response:
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    if len(chunks) + len(chunk) > 16 * 1024:
                        raise ConsumerError("worker_cancel_response_too_large")
                    chunks.extend(chunk)
                response.raise_for_status()
                payload = json.loads(chunks)
        if not isinstance(payload, dict) or payload.get("job_id") != job_id \
                or type(payload.get("cancelled")) is not bool:
            raise ConsumerError("worker_cancel_response_invalid")

    @staticmethod
    def _validate_worker_payload(payload: object, job_id: str, operation: str) -> dict:
        """Bind every worker response to the exact leased job and requested operation."""
        if (
            not isinstance(payload, dict)
            or payload.get("status") not in {"completed", "failed", "cancelled"}
            or payload.get("job_id") != job_id
            or payload.get("operation") != operation
        ):
            raise ConsumerError("worker_result_invalid")
        return payload

    @staticmethod
    def _safe_result(operation: str, payload: dict) -> dict:
        """Validate and persist only bounded, operation-specific worker metadata."""
        if not isinstance(payload, dict) or payload.get("operation") != operation:
            raise ConsumerError("worker_result_operation_invalid")

        def count(value: object, maximum: int, code: str) -> int:
            if type(value) is not int or value < 0 or value > maximum:
                raise ConsumerError(code)
            return value

        def short_text(value: object, maximum: int, code: str, *, allow_empty: bool = False) -> str:
            if (not isinstance(value, str) or len(value) > maximum
                    or (not allow_empty and not value.strip())
                    or any(ord(char) < 32 and char not in "\\t" for char in value)):
                raise ConsumerError(code)
            return value

        if operation == "apk.inspect":
            artifact = payload.get("artifact")
            apk = payload.get("apk")
            if not isinstance(artifact, dict) or not isinstance(apk, dict):
                raise ConsumerError("apk_inspection_result_invalid")
            name = short_text(artifact.get("name"), 128, "apk_artifact_name_invalid")
            digest = artifact.get("sha256")
            if name != "input.apk" or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ConsumerError("apk_artifact_metadata_invalid")
            size = count(artifact.get("size_bytes"), 512 * 1024 * 1024, "apk_artifact_size_invalid")
            entry_count = count(apk.get("entry_count"), 100_000, "apk_entry_count_invalid")
            if type(apk.get("has_android_manifest")) is not bool:
                raise ConsumerError("apk_manifest_flag_invalid")
            samples = apk.get("sample_entries")
            if (not isinstance(samples, list) or len(samples) > 500
                    or any(not isinstance(item, str) or len(item) > 1024 for item in samples)):
                raise ConsumerError("apk_sample_entries_invalid")
            return {"operation": operation,
                    "artifact": {"name": name, "size_bytes": size, "sha256": digest},
                    "apk": {"entry_count": entry_count,
                            "has_android_manifest": apk["has_android_manifest"],
                            "sample_entries": samples}}

        if operation in {"apk.decompile", "apk.decode_resources"}:
            expected_tool = "jadx" if operation == "apk.decompile" else "apktool"
            expected_directory = "jadx-output" if operation == "apk.decompile" else "apktool-output"
            tool = short_text(payload.get("tool"), 32, "apk_tool_invalid")
            directory = short_text(payload.get("output_directory"), 64, "apk_output_directory_invalid")
            if tool != expected_tool or directory != expected_directory:
                raise ConsumerError("apk_output_identity_invalid")
            files = count(payload.get("output_file_count"), 100_000, "apk_output_count_invalid")
            return {"operation": operation, "tool": tool,
                    "output_directory": directory, "output_file_count": files}

        if operation not in SOURCE_OPERATIONS:
            raise ConsumerError("unsupported_result_operation")
        expected_tool = {"source.semgrep": "semgrep", "secrets.gitleaks": "gitleaks",
                         "filesystem.trivy": "trivy"}[operation]
        tool = short_text(payload.get("tool"), 32, "scanner_tool_invalid")
        version = short_text(payload.get("tool_version"), 100, "scanner_version_invalid")
        if tool != expected_tool:
            raise ConsumerError("scanner_tool_mismatch")
        file_count = count(payload.get("scanned_file_count"), 100_000, "scan_file_count_invalid")
        scanned_bytes = count(payload.get("scanned_bytes"), 2 * 1024 * 1024 * 1024,
                              "scan_byte_count_invalid")
        summary = payload.get("summary")
        if not isinstance(summary, dict):
            raise ConsumerError("worker_scan_summary_invalid")
        findings = summary.get("findings")
        if not isinstance(findings, list) or len(findings) > 1000:
            raise ConsumerError("worker_scan_findings_invalid")
        safe_findings = []
        for item in findings:
            if not isinstance(item, dict):
                raise ConsumerError("worker_scan_finding_invalid")
            safe_item = {}
            for key in ("rule_id", "path", "severity", "target", "id", "category"):
                if key in item and item[key] is not None:
                    safe_item[key] = short_text(item[key], 1024, "worker_scan_finding_field_invalid",
                                                allow_empty=True)
            if "line" in item and item["line"] is not None:
                safe_item["line"] = count(item["line"], 10_000_000, "worker_scan_line_invalid")
            if item.get("redacted") is True:
                safe_item["redacted"] = True
            if not safe_item:
                raise ConsumerError("worker_scan_finding_empty")
            safe_findings.append(safe_item)
        safe_summary = {
            "finding_count": count(summary.get("finding_count"), 10_000_000,
                                   "worker_scan_finding_count_invalid"),
            "findings": safe_findings,
        }
        if operation == "source.semgrep":
            safe_summary["error_count"] = count(summary.get("error_count"), 10_000_000,
                                                "worker_scan_error_count_invalid")
        elif operation == "filesystem.trivy":
            counts = summary.get("counts")
            if not isinstance(counts, dict) or set(counts) != {
                "vulnerabilities", "misconfigurations", "secrets", "licenses"
            }:
                raise ConsumerError("trivy_summary_counts_invalid")
            safe_summary["counts"] = {
                key: count(value, 10_000_000, "trivy_summary_count_invalid")
                for key, value in counts.items()
            }
            safe_summary["secret_values_returned"] = False
        else:
            safe_summary["secret_values_returned"] = False
        return {"operation": operation, "tool": tool, "tool_version": version,
                "scanned_file_count": file_count, "scanned_bytes": scanned_bytes,
                "summary": safe_summary}

    def _job_is_cancelled(self, lease: Lease) -> bool:
        current = self.jobs.get_job(job_id=lease.job.job_id, actor_id=lease.job.actor_id)
        return current.status == "cancelled"

    def _finish_failure(self, lease: Lease, code: str) -> None:
        try:
            current = self.jobs.get_job(job_id=lease.job.job_id, actor_id=lease.job.actor_id)
            if current.status not in {"succeeded", "failed", "cancelled"}:
                self.jobs.fail(
                    job_id=lease.job.job_id, worker_id=lease.worker_id,
                    lease_token=lease.lease_token, error_code=code[:100],
                )
        except BrokerError:
            # Cancellation or lease expiry may have won the race. Preserve the terminal state.
            return

    def run_once(self) -> bool:
        lease = self.jobs.claim_next(worker_id=self.worker_id, lease_seconds=self.lease_seconds)
        if lease is None:
            return False
        try:
            self.jobs.mark_running(
                job_id=lease.job.job_id, worker_id=lease.worker_id, lease_token=lease.lease_token
            )
            input_path = self._stage_with_heartbeat(lease)
            if self._job_is_cancelled(lease):
                return True
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(
                    self._invoke_worker, lease.job.job_id, lease.job.operation, input_path
                )
                while True:
                    try:
                        payload = future.result(timeout=self.heartbeat_interval)
                        break
                    except FutureTimeout:
                        if self._job_is_cancelled(lease):
                            try:
                                self._relay_cancel(lease.job.job_id, lease.job.operation)
                            except (httpx.HTTPError, ValueError, ConsumerError):
                                pass
                            return True
                        try:
                            self.jobs.renew_lease(
                                job_id=lease.job.job_id, worker_id=lease.worker_id,
                                lease_token=lease.lease_token, lease_seconds=self.lease_seconds,
                            )
                        except BrokerError:
                            # The outer failure handler relays cancellation exactly once.
                            raise
            if self._job_is_cancelled(lease):
                return True
            status = payload["status"]
            if status == "completed":
                result = self._safe_result(lease.job.operation, payload)
                if lease.job.operation in {"apk.decompile", "apk.decode_resources"}:
                    result["output_artifact"] = self._ingest_reverse_output(lease, result)
                self.jobs.complete(
                    job_id=lease.job.job_id, worker_id=lease.worker_id,
                    lease_token=lease.lease_token, result=result,
                )
            else:
                self._finish_failure(
                    lease, "worker_cancelled" if status == "cancelled" else "worker_failed"
                )
        except (ArtifactError, ArtifactNotFound, BrokerError, ConsumerError, OSError,
                httpx.HTTPError, ValueError):
            try:
                self._relay_cancel(lease.job.job_id, lease.job.operation)
            except (httpx.HTTPError, ValueError, ConsumerError):
                pass
            self._finish_failure(lease, "worker_execution_failed")
        finally:
            _cleanup_workspace(self.workspace_root, lease.job.job_id)
        return True

    def serve_forever(self, poll_interval: float = 2.0) -> None:
        while True:
            try:
                if not self.run_once():
                    time.sleep(poll_interval)
            except (BrokerError, OSError, httpx.HTTPError):
                time.sleep(poll_interval)


def main() -> None:
    jobs = JobStore(os.getenv("UAA_JOB_DB_PATH", "/data/uaa-jobs.sqlite3"))
    artifacts = ArtifactStore(
        os.getenv("UAA_ARTIFACT_ROOT", "/data/uaa-artifacts"),
        os.getenv("UAA_ARTIFACT_DB_PATH", "/data/uaa-artifacts.sqlite3"),
    )
    consumer = DurableWorkerConsumer(
        jobs=jobs,
        artifacts=artifacts,
        worker_url=os.getenv("UAA_WORKER_URL", ""),
        worker_token=os.getenv("UAA_WORKER_TOKEN", ""),
        workspace_root=os.getenv("UAA_WORKER_WORKSPACE_ROOT", "/workspaces"),
        worker_id=os.getenv("UAA_BROKER_WORKER_ID", "uaa-worker-consumer-1"),
        reverse_worker_url=os.getenv("UAA_REVERSE_WORKER_URL", ""),
        reverse_worker_token=os.getenv("UAA_REVERSE_WORKER_TOKEN", ""),
        source_worker_url=os.getenv("UAA_SOURCE_WORKER_URL", ""),
        source_worker_token=os.getenv("UAA_SOURCE_WORKER_TOKEN", ""),
        lease_seconds=int(os.getenv("UAA_JOB_LEASE_SECONDS", "90")),
        heartbeat_interval=float(os.getenv("UAA_JOB_HEARTBEAT_SECONDS", "20")),
    )
    consumer.serve_forever()


if __name__ == "__main__":
    main()
