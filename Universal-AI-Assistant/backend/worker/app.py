"""Internal typed tool worker. Never expose this service directly to the public internet."""
from __future__ import annotations

import hashlib
import json
import hmac
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
import resource
import uuid
from datetime import datetime, timezone
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Universal AI Assistant Tool Worker", version="0.1.0")
WORKSPACE_ROOT = Path(os.getenv("WORKSPACE_ROOT", "/workspaces")).resolve()
WORKER_TOKEN = os.getenv("WORKER_TOKEN", "")
MAX_APK_BYTES = int(os.getenv("MAX_APK_BYTES", str(512 * 1024 * 1024)))
MAX_ENTRIES = 100_000
MAX_APK_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
MAX_APK_ENTRY_BYTES = 512 * 1024 * 1024
MAX_APK_COMPRESSION_RATIO = 200
MAX_TOOL_SECONDS = 300
MAX_TOOL_OUTPUT = 16_000
MAX_SCAN_FILES = 5_000
MAX_SCAN_BYTES = 1024 * 1024 * 1024
MAX_SCAN_REPORT_BYTES = 32 * 1024 * 1024
MAX_SCAN_FINDINGS = 200
MAX_PROCESS_MEMORY_BYTES = int(os.getenv("MAX_PROCESS_MEMORY_BYTES", str(4 * 1024 * 1024 * 1024)))
MAX_PROCESS_FILE_BYTES = int(os.getenv("MAX_PROCESS_FILE_BYTES", str(256 * 1024 * 1024)))
_ACTIVE_PROCESSES: dict[str, subprocess.Popen] = {}
_CANCELLED_JOBS: set[str] = set()
_PROCESS_LOCK = threading.Lock()


def _apply_process_limits() -> None:
    # Linux child-process limits; the disposable container remains the outer security boundary.
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_TOOL_SECONDS, MAX_TOOL_SECONDS + 5))
    resource.setrlimit(resource.RLIMIT_AS, (MAX_PROCESS_MEMORY_BYTES, MAX_PROCESS_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_PROCESS_FILE_BYTES, MAX_PROCESS_FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))


def _terminate_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _run_limited(job_id: uuid.UUID, command: list[str], *, cwd: str, env: dict[str, str],
                 stdout_file, stderr_file) -> subprocess.CompletedProcess:
    process = subprocess.Popen(
        command, cwd=cwd, stdout=stdout_file, stderr=stderr_file, env=env,
        start_new_session=True, preexec_fn=_apply_process_limits,
    )
    key = str(job_id)
    with _PROCESS_LOCK:
        if key in _ACTIVE_PROCESSES:
            _terminate_process(process)
            raise RuntimeError("a process is already registered for this job")
        _ACTIVE_PROCESSES[key] = process
    deadline = time.monotonic() + MAX_TOOL_SECONDS
    try:
        while process.poll() is None:
            with _PROCESS_LOCK:
                cancelled = key in _CANCELLED_JOBS
            if cancelled:
                raise HTTPException(status_code=409, detail="Job was cancelled")
            if time.monotonic() >= deadline:
                _terminate_process(process)
                raise subprocess.TimeoutExpired(command, MAX_TOOL_SECONDS)
            time.sleep(0.1)
        with _PROCESS_LOCK:
            cancelled = key in _CANCELLED_JOBS
        if cancelled:
            raise HTTPException(status_code=409, detail="Job was cancelled")
        return subprocess.CompletedProcess(command, process.returncode)
    finally:
        with _PROCESS_LOCK:
            if _ACTIVE_PROCESSES.get(key) is process:
                _ACTIVE_PROCESSES.pop(key, None)
            _CANCELLED_JOBS.discard(key)


class JobRequest(BaseModel):
    job_id: uuid.UUID
    operation: Literal["apk.inspect", "apk.decompile", "apk.decode_resources", "source.semgrep", "secrets.gitleaks", "filesystem.trivy"]
    input_path: str = Field(min_length=1, max_length=512)


def require_worker_token(authorization: str | None = Header(default=None)) -> None:
    if not WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="Worker authentication is not configured")
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not hmac.compare_digest(supplied, WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Unauthorized worker request")


def resolve_job_input(job_id: uuid.UUID, raw_path: str, allow_directory: bool = False) -> Path:
    job_root_unresolved = WORKSPACE_ROOT / str(job_id)
    if job_root_unresolved.is_symlink():
        raise HTTPException(status_code=400, detail="Job workspace cannot be a symlink")
    job_root = job_root_unresolved.resolve()
    try:
        job_root.relative_to(WORKSPACE_ROOT)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid job workspace")
    relative = Path(raw_path)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        raise HTTPException(status_code=400, detail="Invalid relative input path")
    candidate_unresolved = job_root.joinpath(*relative.parts)
    cursor = job_root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise HTTPException(status_code=400, detail="Symlinks are not allowed in job inputs")
    candidate = candidate_unresolved.resolve()
    try:
        candidate.relative_to(job_root)
    except ValueError:
        raise HTTPException(status_code=400, detail="Input path escapes job workspace")
    if not candidate.exists() or (not candidate.is_file() and not (allow_directory and candidate.is_dir())):
        raise HTTPException(status_code=404, detail="Input artifact not found")
    return candidate


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "internal-tool-worker"}


@app.get("/v1/tools/probe", dependencies=[Depends(require_worker_token)])
def probe_tools() -> dict:
    # A positive result means only that the executable exists in this image.
    # The caller must not infer device access or end-to-end job readiness.
    executables = {
        "git": "git", "python": "python3", "node": "node", "java": "java",
        "adb": "adb", "android-sdk": "sdkmanager", "gradle": "gradle", "jadx": "jadx", "apktool": "apktool",
        "semgrep": "semgrep", "gitleaks": "gitleaks", "trivy": "trivy",
    }
    results = {}
    checked_at = datetime.now(timezone.utc).isoformat()
    for tool_id, executable in executables.items():
        location = shutil.which(executable)
        version = None
        if location:
            try:
                # A few CLIs use a subcommand rather than the conventional --version flag.
                version_args = {
                    "adb": ["version"],
                    "gitleaks": ["version"],
                }.get(tool_id, ["--version"])
                result = subprocess.run(
                    [location, *version_args], capture_output=True, text=True,
                    timeout=5, check=False, env={"PATH": os.environ.get("PATH", "")}
                )
                version = (result.stdout or result.stderr).strip()[:200] or None
            except (OSError, subprocess.TimeoutExpired):
                version = None
        results[tool_id] = {"toolId": tool_id, "availability": "available" if location else "missing",
            "version": version, "checkedAt": checked_at}
    return {"tools": results, "checkedAt": checked_at}


@app.post("/v1/jobs/{job_id}/cancel", dependencies=[Depends(require_worker_token)])
def cancel_running_job(job_id: uuid.UUID) -> dict:
    with _PROCESS_LOCK:
        process = _ACTIVE_PROCESSES.get(str(job_id))
        if process is None:
            return {"job_id": str(job_id), "running": False, "cancelled": False}
        _CANCELLED_JOBS.add(str(job_id))
    _terminate_process(process)
    return {"job_id": str(job_id), "running": False, "cancelled": True}


@app.post("/v1/jobs", dependencies=[Depends(require_worker_token)])
def run_job(request: JobRequest) -> dict:
    is_scan = request.operation in {"source.semgrep", "secrets.gitleaks", "filesystem.trivy"}
    source = resolve_job_input(request.job_id, request.input_path, allow_directory=is_scan)
    if is_scan:
        if not source.is_dir():
            raise HTTPException(status_code=415, detail="Security scan operations require a source directory")
        return run_security_scan(source, request)
    if source.suffix.lower() != ".apk":
        raise HTTPException(status_code=415, detail="APK operations accept APK files only")
    if source.stat().st_size > MAX_APK_BYTES:
        raise HTTPException(status_code=413, detail="APK exceeds configured size limit")
    _validate_apk_container(source)
    if request.operation == "apk.inspect":
        return inspect_apk(source, request.job_id, request.operation)
    return run_apk_tool(source, request)


def _validate_apk_container(source: Path) -> None:
    try:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise HTTPException(status_code=413, detail="APK contains too many ZIP entries")
            total_uncompressed = 0
            has_manifest = False
            for entry in entries:
                name = entry.filename
                normalized = name.replace("\\", "/")
                path_parts = normalized.rstrip("/").split("/")
                if (not name or "\x00" in name or normalized.startswith("/")
                        or any(part in ("", ".", "..") for part in path_parts)
                        or stat.S_ISLNK((entry.external_attr >> 16) & 0o170000)):
                    raise HTTPException(status_code=422, detail="APK contains an unsafe ZIP entry path or link")
                if entry.flag_bits & 0x1:
                    raise HTTPException(status_code=422, detail="Encrypted APK entries are not supported")
                if entry.is_dir():
                    continue
                if entry.file_size > MAX_APK_ENTRY_BYTES:
                    raise HTTPException(status_code=413, detail="APK contains an oversized ZIP entry")
                total_uncompressed += entry.file_size
                if total_uncompressed > MAX_APK_UNCOMPRESSED_BYTES:
                    raise HTTPException(status_code=413, detail="APK expands beyond the allowed uncompressed size")
                ratio = entry.file_size / max(entry.compress_size, 1)
                if ratio > MAX_APK_COMPRESSION_RATIO:
                    raise HTTPException(status_code=413, detail="APK contains a suspicious compression ratio")
                if name == "AndroidManifest.xml":
                    has_manifest = True
            if not has_manifest:
                raise HTTPException(status_code=422, detail="APK is missing AndroidManifest.xml")
    except zipfile.BadZipFile:
        raise HTTPException(status_code=422, detail="Input is not a valid APK/ZIP archive")


def inspect_apk(source: Path, job_id: uuid.UUID, operation: str) -> dict:
    try:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise HTTPException(status_code=413, detail="APK contains too many ZIP entries")
            names = [entry.filename for entry in entries[:500]]
            manifest = next((entry for entry in entries if entry.filename == "AndroidManifest.xml"), None)
            digest = hashlib.sha256()
            with source.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            return {
                "job_id": str(job_id),
                "operation": operation,
                "status": "completed",
                "artifact": {
                    "name": source.name,
                    "size_bytes": source.stat().st_size,
                    "sha256": digest.hexdigest(),
                },
                "apk": {
                    "entry_count": len(entries),
                    "has_android_manifest": manifest is not None,
                    "sample_entries": names,
                },
            }
    except zipfile.BadZipFile:
        raise HTTPException(status_code=422, detail="Input is not a valid APK/ZIP archive")



def _scan_tree_limits(source: Path) -> tuple[int, int]:
    file_count = 0
    total_bytes = 0
    for item in source.rglob("*"):
        if item.is_symlink():
            raise HTTPException(status_code=400, detail="Symlinks are not allowed in source scan inputs")
        if item.is_file():
            file_count += 1
            total_bytes += item.stat().st_size
            if file_count > MAX_SCAN_FILES or total_bytes > MAX_SCAN_BYTES:
                raise HTTPException(status_code=413, detail="Source tree exceeds security scan limits")
    return file_count, total_bytes


def _scan_summary(operation: str, report_path: Path) -> dict:
    if not report_path.exists():
        raise HTTPException(status_code=422, detail="Scanner did not produce a report")
    if report_path.stat().st_size > MAX_SCAN_REPORT_BYTES:
        raise HTTPException(status_code=413, detail="Security scan report exceeds size limit")
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="Scanner returned an invalid JSON report")

    findings = []
    if operation == "source.semgrep":
        if (not isinstance(payload, dict)
                or not isinstance(payload.get("results", []), list)
                or not isinstance(payload.get("errors", []), list)
                or any(not isinstance(item, dict) for item in payload.get("results", []))):
            raise HTTPException(status_code=422, detail="Semgrep returned an invalid report structure")
        for item in payload.get("results", []):
            extra = item.get("extra") or {}
            start = item.get("start") or {}
            if not isinstance(extra, dict) or not isinstance(start, dict):
                raise HTTPException(status_code=422, detail="Semgrep returned malformed finding metadata")
            findings.append({
                "rule_id": item.get("check_id"),
                "path": item.get("path"),
                "line": start.get("line"),
                "severity": extra.get("severity"),
            })
        return {"finding_count": len(payload.get("results", [])),
                "error_count": len(payload.get("errors", [])), "findings": findings[:MAX_SCAN_FINDINGS]}
    if operation == "secrets.gitleaks":
        if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
            raise HTTPException(status_code=422, detail="Gitleaks returned an invalid report structure")
        items = payload
        for item in items:
            findings.append({
                "rule_id": item.get("RuleID"),
                "path": item.get("File"),
                "line": item.get("StartLine"),
                "severity": "secret",
                "redacted": True,
            })
        return {"finding_count": len(items), "findings": findings[:MAX_SCAN_FINDINGS],
                "secret_values_returned": False}
    if not isinstance(payload, dict) or not isinstance(payload.get("Results") or [], list):
        raise HTTPException(status_code=422, detail="Trivy returned an invalid report structure")
    results = payload.get("Results") or []
    counts = {"vulnerabilities": 0, "misconfigurations": 0, "secrets": 0, "licenses": 0}
    for target in results:
        if not isinstance(target, dict):
            raise HTTPException(status_code=422, detail="Trivy returned malformed target metadata")
        target_name = target.get("Target")
        for field, key in (("Vulnerabilities", "vulnerabilities"),
                           ("Misconfigurations", "misconfigurations"),
                           ("Secrets", "secrets"), ("Licenses", "licenses")):
            items = target.get(field) or []
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise HTTPException(status_code=422, detail="Trivy returned malformed finding metadata")
            counts[key] += len(items)
            for item in items:
                findings.append({
                    "target": target_name,
                    "id": item.get("VulnerabilityID") or item.get("ID") or item.get("RuleID"),
                    "severity": item.get("Severity"),
                    "category": key,
                })
    return {"counts": counts, "finding_count": len(findings),
            "findings": findings[:MAX_SCAN_FINDINGS], "secret_values_returned": False}


def _scanner_version(tool_id: str, binary: str) -> str:
    args = ["version"] if tool_id == "gitleaks" else ["--version"]
    try:
        result = subprocess.run(
            [binary, *args], capture_output=True, text=True, timeout=5, check=False,
            env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status_code=503, detail=f"{tool_id} version could not be verified") from exc
    version = (result.stdout or result.stderr).strip()[:100]
    if result.returncode != 0 or not version:
        raise HTTPException(status_code=503, detail=f"{tool_id} version could not be verified")
    return version


def run_security_scan(source: Path, request: JobRequest) -> dict:
    tool_id, args = {
        "source.semgrep": ("semgrep", ["scan", "--json", "--metrics=off", "--quiet",
            "--config", "/opt/uaa-rules/semgrep.yml", "--no-git-ignore"]),
        "secrets.gitleaks": ("gitleaks", ["detect", "--no-banner", "--no-color",
            "--redact=100", "--report-format", "json"]),
        "filesystem.trivy": ("trivy", ["fs", "--quiet", "--offline-scan", "--skip-db-update",
            "--skip-java-db-update", "--format", "json",
            "--scanners", "vuln,misconfig,secret,license"]),
    }[request.operation]
    binary = shutil.which(tool_id)
    if not binary:
        raise HTTPException(status_code=503, detail=f"{tool_id} is not installed in this worker image")
    tool_version = _scanner_version(tool_id, binary)
    file_count, total_bytes = _scan_tree_limits(source)
    with tempfile.TemporaryDirectory(prefix="uaa-scan-") as temp_dir:
        report_path = Path(temp_dir) / "report.json"
        if request.operation == "secrets.gitleaks":
            command = [binary, *args, "--report-path", str(report_path), "--source", str(source)]
        else:
            command = [binary, *args, str(source)]
        try:
            with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
                result = _run_limited(request.job_id, command, cwd=str(source), stdout_file=stdout_file,
                    stderr_file=stderr_file,
                    env={"PATH": os.environ.get("PATH", ""), "HOME": str(source), "LANG": "C.UTF-8",
                         "TRIVY_CACHE_DIR": os.getenv("TRIVY_CACHE_DIR", "/opt/trivy-cache")})
                if request.operation != "secrets.gitleaks":
                    stdout_file.seek(0, os.SEEK_END)
                    if stdout_file.tell() > MAX_SCAN_REPORT_BYTES:
                        raise HTTPException(status_code=413, detail="Security scan report exceeds size limit")
                    stdout_file.seek(0)
                    report_path.write_bytes(stdout_file.read(MAX_SCAN_REPORT_BYTES + 1))
                stderr_file.seek(0, os.SEEK_END)
                stderr_size = stderr_file.tell()
                stderr_file.seek(max(0, stderr_size - MAX_TOOL_OUTPUT))
                stderr = stderr_file.read(MAX_TOOL_OUTPUT).decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            raise HTTPException(status_code=408, detail=f"{tool_id} scan timed out")
        except OSError:
            raise HTTPException(status_code=500, detail=f"{tool_id} could not be started")
        if request.operation == "secrets.gitleaks" and stderr:
            # Do not surface raw scanner diagnostics; only redacted findings are returned.
            stderr = "Gitleaks diagnostics suppressed to prevent accidental secret disclosure."
        if result.returncode not in (0, 1):
            raise HTTPException(status_code=422, detail={"tool": tool_id, "exit_code": result.returncode,
                "stderr": stderr})
        summary = _scan_summary(request.operation, report_path)
    return {"job_id": str(request.job_id), "operation": request.operation, "status": "completed",
        "tool": tool_id, "tool_version": tool_version,
        "scanned_file_count": file_count, "scanned_bytes": total_bytes,
        "summary": summary, "stderr": stderr}



def run_apk_tool(source: Path, request: JobRequest) -> dict:
    tool_id = "jadx" if request.operation == "apk.decompile" else "apktool"
    binary = shutil.which(tool_id)
    if not binary:
        raise HTTPException(status_code=503, detail=f"{tool_id} is not installed in this worker image")
    job_root = (WORKSPACE_ROOT / str(request.job_id)).resolve()
    output_dir = job_root / ("jadx-output" if tool_id == "jadx" else "apktool-output")
    if output_dir.exists() or output_dir.is_symlink():
        raise HTTPException(status_code=409, detail="Output already exists for this job")
    output_dir.mkdir(mode=0o2770)
    os.chmod(output_dir, 0o2770)
    command = [binary, "--output-dir", str(output_dir), str(source)] if tool_id == "jadx" else [binary, "d", "-f", "-o", str(output_dir), str(source)]
    try:
        with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
            result = _run_limited(request.job_id, command, cwd=str(job_root), stdout_file=stdout_file,
                stderr_file=stderr_file,
                env={"PATH": os.environ.get("PATH", ""), "HOME": str(job_root), "LANG": "C.UTF-8"})
            stdout_file.seek(0, os.SEEK_END)
            stdout_size = stdout_file.tell()
            stdout_file.seek(max(0, stdout_size - MAX_TOOL_OUTPUT))
            stdout = stdout_file.read(MAX_TOOL_OUTPUT).decode("utf-8", errors="replace")
            stderr_file.seek(0, os.SEEK_END)
            stderr_size = stderr_file.tell()
            stderr_file.seek(max(0, stderr_size - MAX_TOOL_OUTPUT))
            stderr = stderr_file.read(MAX_TOOL_OUTPUT).decode("utf-8", errors="replace")
    except HTTPException:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise
    except subprocess.TimeoutExpired:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise HTTPException(status_code=408, detail=f"{tool_id} timed out")
    except OSError:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"{tool_id} could not be started")
    if result.returncode != 0:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail={"tool": tool_id, "exit_code": result.returncode, "stdout": stdout, "stderr": stderr})
    output_files = sum(1 for item in output_dir.rglob("*") if item.is_file())
    return {"job_id": str(request.job_id), "operation": request.operation, "status": "completed",
        "tool": tool_id, "output_directory": output_dir.name, "output_file_count": output_files,
        "stdout": stdout, "stderr": stderr}


@app.get("/")
def root() -> dict:
    return {"service": "Universal AI Assistant worker", "docs": "disabled in production deployment"}
