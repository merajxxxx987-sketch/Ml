from __future__ import annotations

import os
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

_TOOL_IDS = {
    "git", "python", "node", "java", "adb", "android-sdk", "gradle",
    "jadx", "apktool", "semgrep", "gitleaks", "trivy",
}


def _config() -> tuple[str, str]:
    base = os.getenv("UAA_WORKER_URL", "").rstrip("/")
    token = os.getenv("UAA_WORKER_TOKEN", "")
    if not base or len(token) < 32:
        raise HTTPException(status_code=503, detail="Private tool worker is not configured.")
    try:
        parsed = urlparse(base)
        local = parsed.hostname in {"localhost", "127.0.0.1"}
        if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
            raise ValueError("HTTPS required")
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Invalid worker URL")
        if parsed.path not in ("", "/") or (not local and parsed.port not in (None, 443)) or (local and parsed.port not in (None, 80, 8080)):
            raise ValueError("Invalid worker URL")
    except ValueError as error:
        raise HTTPException(status_code=503, detail="Private tool worker URL is invalid.") from error
    return base, token


async def probe_tools() -> dict:
    base, token = _config()
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=4.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.get(
                base + "/v1/tools/probe",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            )
        if len(response.content) > 128 * 1024:
            raise HTTPException(status_code=502, detail="Tool worker probe response exceeded its limit.")
        response.raise_for_status()
        payload = response.json()
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=502, detail="Private tool worker probe failed.") from error

    raw_tools = payload.get("tools") if isinstance(payload, dict) else None
    if not isinstance(raw_tools, dict) or len(raw_tools) > len(_TOOL_IDS):
        raise HTTPException(status_code=502, detail="Tool worker returned an invalid probe report.")
    tools = {}
    for tool_id, item in raw_tools.items():
        if tool_id not in _TOOL_IDS or not isinstance(item, dict):
            continue
        availability = item.get("availability")
        if availability not in {"available", "missing"}:
            continue
        version = item.get("version")
        checked_at = item.get("checkedAt")
        tools[tool_id] = {
            "toolId": tool_id,
            "availability": availability,
            "version": version[:200] if isinstance(version, str) else None,
            "checkedAt": checked_at[:64] if isinstance(checked_at, str) else None,
        }
    checked_at = payload.get("checkedAt")
    return {
        "configured": True,
        "tools": tools,
        "checkedAt": checked_at[:64] if isinstance(checked_at, str) else None,
        "source": "authenticated-private-worker-probe",
    }


_JOB_OPERATIONS = {
    "apk.inspect", "apk.decompile", "apk.decode_resources",
    "source.semgrep", "secrets.gitleaks", "filesystem.trivy",
}


async def run_job(job_id: str, operation: str, input_path: str) -> dict:
    """Execute a single typed operation in the private worker; no command strings cross this boundary."""
    import json
    import uuid

    try:
        normalized_job_id = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(status_code=400, detail="Worker job identifier is invalid.") from error
    if operation not in _JOB_OPERATIONS:
        raise HTTPException(status_code=400, detail="Worker operation is not allowlisted.")
    if (not isinstance(input_path, str) or not input_path or len(input_path) > 512
            or input_path.startswith("/") or "\\" in input_path
            or any(part in ("", ".", "..") for part in input_path.split("/"))):
        raise HTTPException(status_code=400, detail="Worker input path must be a safe relative path.")

    base, token = _config()
    body = {"job_id": normalized_job_id, "operation": operation, "input_path": input_path}
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(310.0, connect=5.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.post(
                base + "/v1/jobs",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
                json=body,
            )
        if len(response.content) > 1_000_000:
            raise HTTPException(status_code=502, detail="Tool worker result exceeded its response limit.")
        response.raise_for_status()
        payload = response.json()
        if (not isinstance(payload, dict)
                or payload.get("job_id") != normalized_job_id
                or not isinstance(payload.get("status"), str)
                or payload.get("status") not in {"completed", "failed", "cancelled"}
                or ("operation" in payload and payload.get("operation") != operation)):
            raise HTTPException(status_code=502, detail="Tool worker returned a mismatched or invalid job result.")
        return payload
    except HTTPException:
        raise
    except httpx.HTTPStatusError as error:
        status = error.response.status_code if error.response.status_code in (409,) else (503 if error.response.status_code in (401, 403, 404, 503) else 502)
        raise HTTPException(status_code=status, detail="Private tool worker rejected or failed the typed job.") from error
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=502, detail="Private tool worker job request failed.") from error


async def cancel_job(job_id: str) -> dict:
    """Request cancellation of a currently running typed job in the private worker."""
    import uuid

    try:
        normalized_job_id = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(status_code=400, detail="Worker job identifier is invalid.") from error
    base, token = _config()
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=4.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.post(
                base + "/v1/jobs/" + normalized_job_id + "/cancel",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
            )
        if len(response.content) > 16 * 1024:
            raise HTTPException(status_code=502, detail="Worker cancellation response exceeded its limit.")
        response.raise_for_status()
        payload = response.json()
        if (not isinstance(payload, dict) or payload.get("job_id") != normalized_job_id
                or type(payload.get("cancelled")) is not bool):
            raise HTTPException(status_code=502, detail="Worker returned an invalid cancellation response.")
        return {"jobId": normalized_job_id, "cancelled": payload["cancelled"]}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as error:
        status = 503 if error.response.status_code in (401, 403, 404, 503) else 502
        raise HTTPException(status_code=status, detail="Private tool worker cancellation failed.") from error
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(status_code=502, detail="Private tool worker cancellation request failed.") from error
