"""Owner-scoped specialist agent configuration."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

AGENTS = {"mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel", "skeptic"}
PROVIDERS = {"gemini", "qwen", "groq", "openrouter"}
ALWAYS_ENABLED = {"atlas", "skeptic"}


def _connect() -> sqlite3.Connection:
    configured_path = os.getenv("UAA_AGENT_CONFIG_DB_PATH")
    raw = configured_path or "/data/uaa-agent-config.sqlite3"
    path = Path(raw)
    if raw != ":memory:":
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        except PermissionError:
            # Production deployments must configure a writable persistent volume.
            # This fallback is only for local/CI runs with no explicit DB path.
            if configured_path:
                raise
            raw = str(Path(tempfile.gettempdir()) / f"uaa-agent-config-{os.getpid()}.sqlite3")
            path = Path(raw)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("""
        CREATE TABLE IF NOT EXISTS agent_configs (
            actor_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
            custom_instructions TEXT NOT NULL,
            provider_preference_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(actor_id,workspace_id,agent_id)
        )
    """)
    if raw != ":memory:":
        try:
            os.chmod(path.parent, 0o700)
            os.chmod(raw, 0o600)
        except OSError:
            pass
    return db


def _default(agent_id: str, providers: list[str]) -> dict[str, Any]:
    return {"agentId": agent_id, "enabled": True, "customInstructions": "",
            "providerPreference": list(providers), "updatedAt": None}


def list_configs(actor_id: str, workspace_id: str, defaults: dict[str, list[str]]) -> list[dict]:
    db = _connect()
    try:
        rows = db.execute(
            "SELECT * FROM agent_configs WHERE actor_id=? AND workspace_id=?",
            (actor_id, workspace_id),
        ).fetchall()
        saved = {row["agent_id"]: row for row in rows}
        result = []
        for agent_id in sorted(AGENTS):
            row = saved.get(agent_id)
            if row is None:
                result.append(_default(agent_id, defaults.get(agent_id, [])))
            else:
                result.append({
                    "agentId": agent_id, "enabled": bool(row["enabled"]),
                    "customInstructions": row["custom_instructions"],
                    "providerPreference": json.loads(row["provider_preference_json"]),
                    "updatedAt": row["updated_at"],
                })
        return result
    finally:
        db.close()


def get_config(actor_id: str, workspace_id: str, agent_id: str, defaults: list[str]) -> dict:
    if agent_id not in AGENTS:
        raise KeyError("agent_not_found")
    db = _connect()
    try:
        row = db.execute(
            "SELECT * FROM agent_configs WHERE actor_id=? AND workspace_id=? AND agent_id=?",
            (actor_id, workspace_id, agent_id),
        ).fetchone()
        if row is None:
            return _default(agent_id, defaults)
        return {
            "agentId": agent_id, "enabled": bool(row["enabled"]),
            "customInstructions": row["custom_instructions"],
            "providerPreference": json.loads(row["provider_preference_json"]),
            "updatedAt": row["updated_at"],
        }
    finally:
        db.close()


def save_config(actor_id: str, workspace_id: str, agent_id: str, payload: dict,
                defaults: list[str]) -> dict:
    if agent_id not in AGENTS:
        raise KeyError("agent_not_found")
    if not isinstance(payload, dict) or type(payload.get("enabled")) is not bool:
        raise ValueError("Agent enabled setting must be boolean.")
    enabled = payload["enabled"]
    if agent_id in ALWAYS_ENABLED and not enabled:
        raise ValueError("Atlas and Skeptic are required core agents and cannot be disabled.")
    instructions = payload.get("customInstructions", "")
    if not isinstance(instructions, str) or len(instructions) > 2000:
        raise ValueError("Custom instructions must be text up to 2,000 characters.")
    if any(ord(char) < 32 and char not in "\n\t\r" for char in instructions):
        raise ValueError("Custom instructions contain unsupported control characters.")
    providers = payload.get("providerPreference", defaults)
    if (not isinstance(providers, list) or not 1 <= len(providers) <= 4 or
            any(not isinstance(item, str) or item not in PROVIDERS for item in providers) or
            len(set(providers)) != len(providers)):
        raise ValueError("Provider preference must contain one to four unique supported providers.")
    if any(not isinstance(item, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", item) for item in providers):
        raise ValueError("Provider preference contains an invalid identifier.")
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            INSERT INTO agent_configs(actor_id,workspace_id,agent_id,enabled,custom_instructions,provider_preference_json,updated_at)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(actor_id,workspace_id,agent_id) DO UPDATE SET
              enabled=excluded.enabled,custom_instructions=excluded.custom_instructions,
              provider_preference_json=excluded.provider_preference_json,updated_at=excluded.updated_at
        """, (actor_id, workspace_id, agent_id, 1 if enabled else 0, instructions,
              json.dumps(providers, separators=(",", ":")), now))
        db.commit()
        return get_config(actor_id, workspace_id, agent_id, defaults)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
