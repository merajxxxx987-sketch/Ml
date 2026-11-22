"""Internal typed tool worker. Never expose this service directly to the public internet."""
from __future__ import annotations

import hashlib
import hmac
import os
import shutil
import subprocess
import uuid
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


class JobRequest(BaseModel):
    job_id: uuid.UUID
    operation: Literal["apk.inspect"]
    input_path: str = Field(min_length=1, max_length=512)


def require_worker_token(authorization: str | None = Header(default=None)) -> None:
    if not WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="Worker authentication is not configured")
    supplied = authorization.removeprefix("Bearer ") if authorization else ""
    if not hmac.compare_digest(supplied, WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Unauthorized worker request")


def resolve_job_input(job_id: uuid.UUID, raw_path: str) -> Path:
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
    if not candidate.is_file():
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
        "adb": "adb", "gradle": "gradle", "jadx": "jadx", "apktool": "apktool",
        "semgrep": "semgrep", "gitleaks": "gitleaks", "trivy": "trivy",
        "mobsf": "mobsf",
    }
    results = {}
    for tool_id, executable in executables.items():
        location = shutil.which(executable)
        version = None
        if location:
            try:
                result = subprocess.run(
                    [location, "--version"], capture_output=True, text=True,
                    timeout=5, check=False, env={"PATH": os.environ.get("PATH", "")}
                )
                version = (result.stdout or result.stderr).strip()[:200] or None
            except (OSError, subprocess.TimeoutExpired):
                version = None
        results[tool_id] = {"availability": "available" if location else "missing", "version": version}
    return {"tools": results}


@app.post("/v1/jobs", dependencies=[Depends(require_worker_token)])
def run_job(request: JobRequest) -> dict:
    source = resolve_job_input(request.job_id, request.input_path)
    if source.suffix.lower() != ".apk":
        raise HTTPException(status_code=415, detail="apk.inspect accepts APK files only")
    if source.stat().st_size > MAX_APK_BYTES:
        raise HTTPException(status_code=413, detail="APK exceeds configured size limit")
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
                "job_id": str(request.job_id),
                "operation": request.operation,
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


@app.get("/")
def root() -> dict:
    return {"service": "Universal AI Assistant worker", "docs": "disabled in production deployment"}
