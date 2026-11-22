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
