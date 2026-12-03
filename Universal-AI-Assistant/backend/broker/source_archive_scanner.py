"""Quarantine-time source archive scanner using the private typed worker.

The archive is never extracted with ZipFile.extract/extractall. Every member is
validated and copied into a UUID-scoped workspace shared with the private worker.
Approval is impossible unless all scanners return valid reports and an explicitly
configured server-side policy returns exactly "approved".
"""
from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import re
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Callable
from urllib.parse import urlparse

import httpx

try:
    from .artifact_store import MAX_ARCHIVE_ENTRIES, MAX_ARCHIVE_PATH_DEPTH, MAX_COMPRESSION_RATIO, MAX_EXPANDED_BYTES
    from .scanner_adapter import ScannerVerdict
except ImportError:  # standalone broker imports
    from artifact_store import MAX_ARCHIVE_ENTRIES, MAX_ARCHIVE_PATH_DEPTH, MAX_COMPRESSION_RATIO, MAX_EXPANDED_BYTES
    from scanner_adapter import ScannerVerdict


class SourceScannerConfigurationError(RuntimeError):
    pass


class SourceArchiveScanError(RuntimeError):
    pass


def load_source_verdict_policy(setting: str | None = None) -> Callable[[dict], str]:
    """Load only a server-configured module:function; no client-supplied code."""
    value = (setting if setting is not None else os.getenv("SOURCE_VERDICT_POLICY", "")).strip()
    if not value or value.count(":") != 1:
        raise SourceScannerConfigurationError("trusted source verdict policy is not configured")
    module_name, function_name = value.split(":", 1)
    identifier = r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$"
    if not re.fullmatch(identifier, module_name) or not re.fullmatch(r"^[A-Za-z_][A-Za-z0-9_]*$", function_name):
        raise SourceScannerConfigurationError("trusted source verdict policy setting is invalid")
    try:
        module = importlib.import_module(module_name)
        policy = getattr(module, function_name)
    except (ImportError, AttributeError) as exc:
        raise SourceScannerConfigurationError("trusted source verdict policy could not be loaded") from exc
    if not callable(policy):
        raise SourceScannerConfigurationError("trusted source verdict policy is not callable")
    return policy


def _worker_base_url(value: str, token: str) -> str:
    if not isinstance(token, str) or len(token) < 32:
        raise SourceScannerConfigurationError("private worker authentication is not configured")
    try:
        parsed = urlparse(value)
        local = parsed.hostname in {"localhost", "127.0.0.1"}
        valid = (parsed.scheme == "https" or (local and parsed.scheme == "http")) and bool(parsed.hostname) \
            and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment \
            and parsed.path in ("", "/") and ((local and parsed.port in (None, 80, 8080)) or
                                                (not local and parsed.port in (None, 443)))
    except ValueError:
        valid = False
    if not valid:
        raise SourceScannerConfigurationError("private worker URL is invalid")
    return value.rstrip("/")


class SourceArchiveScannerBackend:
    def __init__(
        self, *, workspace_root: str | Path, worker_url: str, worker_token: str,
        verdict_policy: Callable[[dict], str], max_entries: int = MAX_ARCHIVE_ENTRIES,
        max_expanded_bytes: int = MAX_EXPANDED_BYTES,
        max_compression_ratio: int = MAX_COMPRESSION_RATIO,
    ):
        if not callable(verdict_policy):
            raise SourceScannerConfigurationError("trusted source verdict policy is required")
        self.workspace_root = Path(workspace_root)
        self.worker_url = _worker_base_url(worker_url, worker_token)
        self.worker_token = worker_token
        self.verdict_policy = verdict_policy
        self.max_entries = max_entries
        self.max_expanded_bytes = max_expanded_bytes
        self.max_compression_ratio = max_compression_ratio

    def _extract_validated(self, stream: BinaryIO, destination: Path) -> str:
        destination.mkdir(mode=0o2770, parents=True, exist_ok=False)
        os.chmod(destination, 0o2770)
        digest = hashlib.sha256()
        archive_file = destination.parent / (destination.name + ".upload.zip")
        total_compressed = 0
        try:
            with archive_file.open("xb") as out:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    total_compressed += len(chunk)
                    if total_compressed > 1024 * 1024 * 1024:
                        raise SourceArchiveScanError("source archive exceeds compressed size limit")
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            names: set[str] = set()
            expanded = 0
            with zipfile.ZipFile(archive_file) as archive:
                infos = archive.infolist()
                if not infos or len(infos) > self.max_entries:
                    raise SourceArchiveScanError("source archive entry count is outside limits")
                for info in infos:
                    raw = info.filename
                    normalized = raw.replace("\\", "/")
                    pure = PurePosixPath(normalized)
                    components = normalized.split("/")
                    if components and components[-1] == "":
                        components.pop()
                    mode = (info.external_attr >> 16) & 0xFFFF
                    file_type = stat.S_IFMT(mode)
                    if (not normalized or "\x00" in normalized or normalized.startswith("/")
                            or any(part in {"", ".", ".."} for part in components)
                            or pure.is_absolute() or ".." in pure.parts or "." in pure.parts
                            or len(pure.parts) > MAX_ARCHIVE_PATH_DEPTH
                            or (len(normalized) >= 2 and normalized[1] == ":")
                            or file_type not in {0, stat.S_IFREG, stat.S_IFDIR}
                            or info.flag_bits & 0x1):
                        raise SourceArchiveScanError("source archive contains an unsafe member")
                    if normalized in names:
                        raise SourceArchiveScanError("source archive contains duplicate member paths")
                    names.add(normalized)
                    expanded += info.file_size
                    if expanded > self.max_expanded_bytes:
                        raise SourceArchiveScanError("source archive expanded size exceeds limits")
                    if info.file_size and info.compress_size == 0:
                        raise SourceArchiveScanError("source archive has an invalid compression ratio")
                    if info.compress_size and info.file_size / info.compress_size > self.max_compression_ratio:
                        raise SourceArchiveScanError("source archive compression ratio exceeds limits")
                for info in infos:
                    normalized = info.filename.replace("\\", "/")
                    target = destination.joinpath(*PurePosixPath(normalized).parts)
                    try:
                        target.resolve().relative_to(destination.resolve())
                    except ValueError as exc:
                        raise SourceArchiveScanError("source archive path escapes workspace") from exc
                    if info.is_dir():
                        target.mkdir(mode=0o2770, parents=True, exist_ok=True)
                        os.chmod(target, 0o2770)
                        continue
                    target.parent.mkdir(mode=0o2770, parents=True, exist_ok=True)
                    os.chmod(target.parent, 0o2770)
                    # Never follow an existing symlink or overwrite an earlier member.
                    if target.is_symlink() or target.exists():
                        raise SourceArchiveScanError("source archive contains a conflicting path")
                    with archive.open(info, "r") as source, target.open("xb") as output:
                        copied = 0
                        while True:
                            chunk = source.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > info.file_size:
                                raise SourceArchiveScanError("source archive member expanded unexpectedly")
                            output.write(chunk)
                        if copied != info.file_size:
                            raise SourceArchiveScanError("source archive member size mismatch")
                    os.chmod(target, 0o640)
            return digest.hexdigest()
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            if isinstance(exc, SourceArchiveScanError):
                raise
            raise SourceArchiveScanError("source archive could not be safely unpacked") from exc
        finally:
            archive_file.unlink(missing_ok=True)

    def _call_worker(self, job_id: str, operation: str, input_path: str) -> dict:
        body = {"job_id": job_id, "operation": operation, "input_path": input_path}
        try:
            with httpx.Client(
                timeout=httpx.Timeout(310.0, connect=5.0),
                follow_redirects=False, trust_env=False,
            ) as client:
                with client.stream(
                    "POST", self.worker_url + "/v1/jobs",
                    headers={"Authorization": "Bearer " + self.worker_token,
                             "Accept": "application/json"},
                    json=body,
                ) as response:
                    chunks = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunks) + len(chunk) > 1_000_000:
                            raise SourceArchiveScanError("source scanner response exceeds limit")
                        chunks.extend(chunk)
                    response.raise_for_status()
                    payload = json.loads(chunks)
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceArchiveScanError("private source scanner request failed") from exc
        if not isinstance(payload, dict) or payload.get("status") != "completed" \
                or payload.get("job_id") != job_id or payload.get("operation") != operation:
            raise SourceArchiveScanError("private source scanner returned an invalid result")
        return payload

    @staticmethod
    def _validate_worker_report(operation: str, report: dict) -> dict:
        expected_tools = {
            "source.semgrep": "semgrep",
            "secrets.gitleaks": "gitleaks",
            "filesystem.trivy": "trivy",
        }
        if operation not in expected_tools or not isinstance(report, dict):
            raise SourceArchiveScanError("private source scanner returned an unsupported report")
        if report.get("tool") != expected_tools[operation]:
            raise SourceArchiveScanError("private source scanner tool identity does not match operation")
        version = report.get("tool_version")
        file_count = report.get("scanned_file_count")
        scanned_bytes = report.get("scanned_bytes")
        if (not isinstance(version, str) or not version.strip() or len(version) > 100
                or not isinstance(file_count, int) or isinstance(file_count, bool)
                or not 0 <= file_count <= MAX_ARCHIVE_ENTRIES
                or not isinstance(scanned_bytes, int) or isinstance(scanned_bytes, bool)
                or not 0 <= scanned_bytes <= MAX_EXPANDED_BYTES):
            raise SourceArchiveScanError("private source scanner returned invalid scan metadata")
        summary = report.get("summary")
        if not isinstance(summary, dict):
            raise SourceArchiveScanError("private source scanner summary is invalid")
        finding_count = summary.get("finding_count")
        findings = summary.get("findings")
        if (not isinstance(finding_count, int) or isinstance(finding_count, bool)
                or not 0 <= finding_count <= 100_000
                or not isinstance(findings, list) or len(findings) > 1000
                or len(findings) > finding_count):
            raise SourceArchiveScanError("private source scanner findings are outside limits")
        allowed_fields = {"rule_id", "path", "line", "severity", "redacted", "target", "id", "category"}
        for finding in findings:
            if not isinstance(finding, dict) or set(finding) - allowed_fields:
                raise SourceArchiveScanError("private source scanner finding has unexpected fields")
            for key in ("rule_id", "path", "severity", "target", "id", "category"):
                value = finding.get(key)
                if value is not None and (not isinstance(value, str) or len(value) > 1024):
                    raise SourceArchiveScanError("private source scanner finding metadata is invalid")
            line = finding.get("line")
            if line is not None and (not isinstance(line, int) or isinstance(line, bool)
                                     or not 1 <= line <= 10_000_000):
                raise SourceArchiveScanError("private source scanner finding line is invalid")
            if operation == "secrets.gitleaks" and finding.get("redacted") is not True:
                raise SourceArchiveScanError("secret scanner finding is not marked redacted")
        if operation == "source.semgrep":
            errors = summary.get("error_count")
            if not isinstance(errors, int) or isinstance(errors, bool) or not 0 <= errors <= 100_000:
                raise SourceArchiveScanError("Semgrep error count is invalid")
        elif operation == "secrets.gitleaks":
            if summary.get("secret_values_returned") is not False:
                raise SourceArchiveScanError("secret scanner did not attest redaction")
        else:
            counts = summary.get("counts")
            required = {"vulnerabilities", "misconfigurations", "secrets", "licenses"}
            if (not isinstance(counts, dict) or set(counts) != required
                    or any(not isinstance(value, int) or isinstance(value, bool)
                           or not 0 <= value <= 100_000 for value in counts.values())
                    or summary.get("secret_values_returned") is not False):
                raise SourceArchiveScanError("Trivy summary is invalid or not redacted")
        return report

    def scan(self, stream: BinaryIO, *, expected_sha256: str, scan_job_id: str) -> ScannerVerdict:
        job_root: Path | None = None
        try:
            self.workspace_root.mkdir(mode=0o2770, parents=True, exist_ok=True)
            if self.workspace_root.is_symlink():
                raise SourceArchiveScanError("scanner workspace root cannot be a symlink")
            root = self.workspace_root.resolve()
            if root != self.workspace_root.absolute():
                raise SourceArchiveScanError("scanner workspace root changed unexpectedly")
            job_id = str(uuid.uuid4())
            job_root = root / job_id
            if job_root.exists() or job_root.is_symlink():
                raise SourceArchiveScanError("scanner job workspace already exists")
            source_dir = job_root / "source"
            job_root.mkdir(mode=0o2770)
            os.chmod(job_root, 0o2770, follow_symlinks=False)
            measured = self._extract_validated(stream, source_dir)
            if not hmac.compare_digest(measured, expected_sha256):
                raise SourceArchiveScanError("source archive digest does not match scanner lease")
            reports = {}
            for operation in ("source.semgrep", "secrets.gitleaks", "filesystem.trivy"):
                reports[operation] = self._validate_worker_report(
                    operation, self._call_worker(job_id, operation, "source"))
            policy_input = {
                "schemaVersion": 1,
                "artifactSha256": measured,
                "scanJobId": scan_job_id,
                "scanners": {
                    operation: {
                        "tool": report.get("tool"),
                        "toolVersion": report.get("tool_version"),
                        "summary": report.get("summary"),
                        "scannedFileCount": report.get("scanned_file_count"),
                        "scannedBytes": report.get("scanned_bytes"),
                    }
                    for operation, report in reports.items()
                },
            }
            versions = [
                reports[operation].get("tool_version")
                for operation in ("source.semgrep", "secrets.gitleaks", "filesystem.trivy")
            ]
            if any(not isinstance(version, str) or not version.strip() or len(version) > 100
                   for version in versions):
                raise SourceArchiveScanError("one or more scanner versions could not be attested")
            engine_version = ";".join(versions)
            if len(engine_version) > 100:
                raise SourceArchiveScanError("combined scanner version attestation exceeds limit")
            decision = self.verdict_policy(policy_input)
            if not isinstance(decision, str) or decision not in {"approved", "rejected"}:
                raise SourceArchiveScanError("trusted source policy returned an invalid decision")
            return ScannerVerdict(
                result=decision, scanned_sha256=measured,
                engine_id="semgrep+gitleaks+trivy",
                engine_version=engine_version,
            )
        finally:
            if job_root is not None:
                try:
                    if job_root.is_dir() and not job_root.is_symlink():
                        shutil.rmtree(job_root)
                except OSError:
                    pass
