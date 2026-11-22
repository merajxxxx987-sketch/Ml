from __future__ import annotations

import base64
import os
import re
from urllib.parse import quote

import httpx
from fastapi import HTTPException

GITHUB_API = "https://api.github.com"
DEFAULT_REPOSITORY = "merajxxxx987-sketch/Ml"
DEFAULT_BRANCH = "work/universal-ai-assistant-foundation"
MAX_FILE_BYTES = 512_000
SAFE_PATH = re.compile(r"^[A-Za-z0-9._/@+-]{1,240}$")
BLOCKED_PARTS = {
    ".git", ".env", ".npmrc", ".ssh", "secrets", "credentials",
    "user_profile", "user-profile", "private",
}
BLOCKED_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".apk", ".aab")
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*['\"][^'\"]{12,}"),
)


def github_config() -> tuple[str, str, str]:
    token = os.getenv("UAA_GITHUB_TOKEN", "")
    repository = os.getenv("UAA_GITHUB_REPOSITORY", DEFAULT_REPOSITORY)
    branch = os.getenv("UAA_GITHUB_BRANCH", DEFAULT_BRANCH)
    if len(token) < 20:
        raise HTTPException(status_code=503, detail="Private GitHub access is not configured on the gateway.")
    if repository != DEFAULT_REPOSITORY or branch != DEFAULT_BRANCH:
        raise HTTPException(status_code=503, detail="GitHub repository or branch is outside the approved project scope.")
    return token, repository, branch


def validate_project_path(path: str) -> str:
    if not isinstance(path, str) or not SAFE_PATH.fullmatch(path):
        raise HTTPException(status_code=400, detail="Repository path is invalid.")
    if path.startswith("/") or "\\" in path or any(part in ("", ".", "..") for part in path.split("/")):
        raise HTTPException(status_code=400, detail="Repository path traversal is not allowed.")
    if not path.startswith("Universal-AI-Assistant/"):
        raise HTTPException(status_code=403, detail="Only the UAA project directory is writable.")
    parts = {part.lower() for part in path.split("/")}
    if parts & BLOCKED_PARTS or any("credential" in part or "secret" in part for part in parts) or path.lower().endswith(BLOCKED_SUFFIXES):
        raise HTTPException(status_code=403, detail="This path is protected from the app GitHub bridge.")
    if any(part.startswith(".") for part in path.split("/")) or any("secret" in part.lower() for part in path.split("/")):
        raise HTTPException(status_code=403, detail="Hidden and secret-related repository paths are protected.")
    return path


async def _request(method: str, endpoint: str, **kwargs) -> dict:
    token, repository, branch = github_config()
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0), follow_redirects=False, trust_env=False) as client:
        response = await client.request(method, f"{GITHUB_API}{endpoint}", headers=headers, **kwargs)
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="GitHub resource was not found in the approved repository.")
    if response.status_code in (401, 403):
        raise HTTPException(status_code=502, detail="GitHub rejected the server-side repository credential or permission.")
    if response.status_code == 409:
        raise HTTPException(status_code=409, detail="GitHub reports a branch or content conflict.")
    if response.status_code == 422:
        raise HTTPException(status_code=422, detail="GitHub rejected the requested repository operation.")
    if response.status_code >= 500:
        raise HTTPException(status_code=502, detail="GitHub is temporarily unavailable.")
    response.raise_for_status()
    if not response.content:
        return {}
    return response.json()


async def status() -> dict:
    token, repository, branch = github_config()
    data = await _request("GET", f"/repos/{repository}")
    return {
        "configured": True,
        "repository": repository,
        "private": bool(data.get("private")),
        "defaultBranch": data.get("default_branch"),
        "workingBranch": branch,
        "permissions": data.get("permissions") or {},
        "writeTarget": "feature-branch-only",
    }


async def list_tree(path: str = "Universal-AI-Assistant") -> dict:
    token, repository, branch = github_config()
    if path != "Universal-AI-Assistant":
        validate_project_path(path)
    data = await _request("GET", f"/repos/{repository}/git/trees/{quote(branch, safe='')}", params={"recursive": "1"})
    entries = []
    prefix = path.rstrip("/") + "/"
    for item in data.get("tree", []):
        item_path = item.get("path", "")
        if item_path == path or item_path.startswith(prefix):
            try:
                validate_project_path(item_path)
            except HTTPException:
                continue
            entries.append({
                "path": item_path,
                "type": item.get("type"),
                "size": item.get("size"),
                "sha": item.get("sha"),
            })
        if len(entries) >= 500:
            break
    return {"repository": repository, "branch": branch, "truncated": bool(data.get("truncated")), "entries": entries}


async def read_file(path: str) -> dict:
    path = validate_project_path(path)
    token, repository, branch = github_config()
    data = await _request("GET", f"/repos/{repository}/contents/{quote(path, safe='/')}", params={"ref": branch})
    if data.get("type") != "file" or data.get("encoding") != "base64":
        raise HTTPException(status_code=415, detail="Only regular UTF-8 text source files are supported.")
    try:
        raw = base64.b64decode(data.get("content", ""), validate=False)
        if len(raw) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Repository file exceeds the read size limit.")
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise HTTPException(status_code=415, detail="Binary repository files cannot be read through this endpoint.") from error
    return {"path": path, "sha": data.get("sha"), "content": text, "size": len(raw), "branch": branch}


async def write_file(path: str, content: str, message: str, *, expected_sha: str | None = None, enforce_expected: bool = False) -> dict:
    path = validate_project_path(path)
    if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Repository write exceeds the 512 KB text limit.")
    if not isinstance(message, str) or not message.strip() or len(message) > 160:
        raise HTTPException(status_code=400, detail="A concise commit message is required.")
    if any(pattern.search(content) for pattern in SECRET_PATTERNS):
        raise HTTPException(status_code=400, detail="Potential credential material was detected; the write was blocked.")
    token, repository, branch = github_config()
    endpoint = f"/repos/{repository}/contents/{quote(path, safe='/')}"
    existing = None
    try:
        existing = await _request("GET", endpoint, params={"ref": branch})
    except HTTPException as error:
        if error.status_code != 404:
            raise
    if enforce_expected and (existing.get("sha") if existing else None) != expected_sha:
        raise HTTPException(status_code=409, detail="The GitHub file changed after the approved proposal was created.")
    payload = {
        "message": message.strip(),
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if existing and existing.get("sha"):
        payload["sha"] = existing["sha"]
    result = await _request("PUT", endpoint, json=payload)
    return {
        "path": path,
        "branch": branch,
        "commitSha": (result.get("commit") or {}).get("sha"),
        "contentSha": (result.get("content") or {}).get("sha"),
        "operation": "updated" if existing else "created",
    }


async def dispatch_build() -> dict:
    token, repository, branch = github_config()
    workflow = ".github/workflows/universal-ai-assistant.yml"
    await _request("POST", f"/repos/{repository}/actions/workflows/universal-ai-assistant.yml/dispatches",
                   json={"ref": branch})
    return {"accepted": True, "repository": repository, "branch": branch, "workflow": workflow}


async def build_status(run_id: int) -> dict:
    token, repository, branch = github_config()
    if type(run_id) is not int or run_id <= 0:
        raise HTTPException(status_code=400, detail="Workflow run ID is invalid.")
    run = await _request("GET", f"/repos/{repository}/actions/runs/{run_id}")
    if run.get("head_branch") != branch:
        raise HTTPException(status_code=403, detail="Only builds from the approved feature branch may be inspected.")
    jobs = await _request("GET", f"/repos/{repository}/actions/runs/{run_id}/jobs", params={"per_page": "100"})
    artifacts = await _request("GET", f"/repos/{repository}/actions/runs/{run_id}/artifacts", params={"per_page": "100"})
    return {
        "id": run.get("id"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "branch": run.get("head_branch"),
        "commit": run.get("head_sha"),
        "jobs": [
            {"name": item.get("name"), "status": item.get("status"), "conclusion": item.get("conclusion")}
            for item in jobs.get("jobs", [])
        ],
        "artifacts": [
            {"id": item.get("id"), "name": item.get("name"), "size": item.get("size_in_bytes"),
             "expired": item.get("expired"), "expiresAt": item.get("expires_at")}
            for item in artifacts.get("artifacts", [])
        ],
    }



async def latest_build_status() -> dict:
    token, repository, branch = github_config()
    runs = await _request(
        "GET",
        f"/repos/{repository}/actions/workflows/universal-ai-assistant.yml/runs",
        params={"branch": branch, "per_page": "1"},
    )
    items = runs.get("workflow_runs", [])
    if not items:
        return {"latest": None, "branch": branch}
    run_id = items[0].get("id")
    if type(run_id) is not int:
        raise HTTPException(status_code=502, detail="GitHub returned an invalid workflow run.")
    return {"latest": await build_status(run_id), "branch": branch}
