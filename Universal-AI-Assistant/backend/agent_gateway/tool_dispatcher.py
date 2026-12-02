from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from fastapi import HTTPException

import worker_bridge


@dataclass
class ToolDispatchError(Exception):
    status_code: int
    public_message: str


SUPPORTED_OPERATIONS = frozenset({
    "apk.inspect", "apk.decompile", "apk.decode_resources",
    "source.semgrep", "secrets.gitleaks", "filesystem.trivy",
})
AGENT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


async def dispatch(playbooks: dict, agent_id: str, operation: str, job_id: str, input_path: str) -> dict:
    """Authorize an agent against its canonical playbook before calling a typed worker operation."""
    if not isinstance(agent_id, str) or not AGENT_ID_PATTERN.fullmatch(agent_id):
        raise ToolDispatchError(400, "Agent identifier is invalid.")
    agent = playbooks.get(agent_id)
    if not isinstance(agent, dict):
        raise ToolDispatchError(404, "Unknown agent.")
    allowed = agent.get("allowedOperations")
    if not isinstance(allowed, list) or operation not in allowed or operation not in SUPPORTED_OPERATIONS:
        raise ToolDispatchError(403, "This agent is not authorized for the requested tool operation.")
    try:
        normalized_job_id = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        raise ToolDispatchError(400, "Job identifier is invalid.")
    if (not isinstance(input_path, str) or not input_path or len(input_path) > 512
            or input_path.startswith("/") or "\\" in input_path
            or any(part in ("", ".", "..") for part in input_path.split("/"))):
        raise ToolDispatchError(400, "Input path must be a safe relative path.")

    try:
        result = await worker_bridge.run_job(normalized_job_id, operation, input_path)
    except HTTPException as error:
        raise ToolDispatchError(error.status_code, error.detail if isinstance(error.detail, str) else "Tool worker request failed.") from error
    if (not isinstance(result, dict)
            or result.get("job_id") != normalized_job_id
            or not isinstance(result.get("status"), str)
            or result.get("status") not in {"completed", "failed", "cancelled"}
            or ("operation" in result and result.get("operation") != operation)):
        raise ToolDispatchError(502, "Tool worker returned a mismatched or invalid job result.")
    return {
        "agentId": agent_id,
        "operation": operation,
        "jobId": normalized_job_id,
        "status": result["status"],
        "result": result,
        "execution": "private-typed-worker",
    }
