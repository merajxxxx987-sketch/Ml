"""Owner-scoped persistent chat conversations for the private UAA gateway."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

AGENTS = {"mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel", "skeptic"}
ROLES = {"user", "assistant"}
_ID = re.compile(r"^[0-9a-f]{32}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    raw = os.getenv("UAA_CHAT_DB_PATH", "/data/uaa-chat.sqlite3")
    path = Path(raw)
    if raw != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            conversation_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            title TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            messages_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS conversations_owner_time ON conversations(actor_id,workspace_id,updated_at)")
    if raw != ":memory:":
        try:
            os.chmod(path.parent, 0o700)
            os.chmod(raw, 0o600)
        except OSError:
            pass
    return db


def _validate(agent_id: Any, title: Any, messages: Any) -> tuple[str, str, list[dict[str, str]], str]:
    if not isinstance(agent_id, str) or agent_id not in AGENTS:
        raise ValueError("Invalid conversation agent.")
    if not isinstance(title, str):
        raise ValueError("Invalid conversation title.")
    safe_title = " ".join(title.split())[:120] or "New conversation"
    if not isinstance(messages, list) or len(messages) > 24:
        raise ValueError("Conversation must contain at most 24 messages.")
    clean: list[dict[str, str]] = []
    total = 0
    for item in messages:
        if not isinstance(item, dict) or item.get("role") not in ROLES:
            raise ValueError("Conversation message role is invalid.")
        content = item.get("content")
        message_agent = item.get("agentId")
        if not isinstance(content, str) or not content.strip() or len(content) > 12000:
            raise ValueError("Conversation message content is invalid.")
        if message_agent is not None and (not isinstance(message_agent, str) or message_agent not in AGENTS):
            raise ValueError("Conversation message agent is invalid.")
        total += len(content)
        if total > 60000:
            raise ValueError("Conversation exceeds the allowed size.")
        clean.append({"role": item["role"], "content": content,
                      **({"agentId": message_agent} if message_agent else {})})
    if not clean:
        raise ValueError("Conversation cannot be empty.")
    encoded = json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > 100 * 1024:
        raise ValueError("Conversation exceeds the storage limit.")
    return safe_title, agent_id, clean, encoded


def _owned(db: sqlite3.Connection, conversation_id: str, actor_id: str, workspace_id: str):
    if not isinstance(conversation_id, str) or not _ID.fullmatch(conversation_id):
        raise ValueError("Invalid conversation identifier.")
    row = db.execute(
        "SELECT * FROM conversations WHERE conversation_id=? AND actor_id=? AND workspace_id=?",
        (conversation_id, actor_id, workspace_id),
    ).fetchone()
    if row is None:
        raise KeyError("conversation_not_found")
    return row


def list_conversations(actor_id: str, workspace_id: str, limit: int = 50) -> list[dict]:
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Conversation history limit must be between 1 and 50.")
    db = _connect()
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
        db.execute("DELETE FROM conversations WHERE actor_id=? AND workspace_id=? AND updated_at<?",
                   (actor_id, workspace_id, cutoff))
        rows = db.execute("""
            SELECT conversation_id,title,agent_id,created_at,updated_at,
                   json_array_length(messages_json) AS message_count
            FROM conversations WHERE actor_id=? AND workspace_id=?
            ORDER BY updated_at DESC LIMIT ?
        """, (actor_id, workspace_id, limit)).fetchall()
        return [{"conversationId": r["conversation_id"], "title": r["title"],
                 "agentId": r["agent_id"], "messageCount": r["message_count"],
                 "createdAt": r["created_at"], "updatedAt": r["updated_at"]} for r in rows]
    finally:
        db.close()


def get_conversation(conversation_id: str, actor_id: str, workspace_id: str) -> dict:
    db = _connect()
    try:
        row = _owned(db, conversation_id, actor_id, workspace_id)
        return {"conversationId": row["conversation_id"], "title": row["title"],
                "agentId": row["agent_id"], "messages": json.loads(row["messages_json"]),
                "createdAt": row["created_at"], "updatedAt": row["updated_at"]}
    finally:
        db.close()


def save_conversation(actor_id: str, workspace_id: str, payload: dict,
                      conversation_id: str | None = None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Conversation payload is invalid.")
    title, agent_id, messages, encoded = _validate(
        payload.get("agentId"), payload.get("title", ""), payload.get("messages")
    )
    now = _now()
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        if conversation_id is None:
            conversation_id = uuid.uuid4().hex
            count = db.execute(
                "SELECT COUNT(*) FROM conversations WHERE actor_id=? AND workspace_id=?",
                (actor_id, workspace_id),
            ).fetchone()[0]
            if count >= 100:
                db.execute("""
                    DELETE FROM conversations WHERE conversation_id IN (
                        SELECT conversation_id FROM conversations WHERE actor_id=? AND workspace_id=?
                        ORDER BY updated_at ASC LIMIT 1
                    )
                """, (actor_id, workspace_id))
            db.execute("""
                INSERT INTO conversations(conversation_id,actor_id,workspace_id,title,agent_id,messages_json,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?)
            """, (conversation_id, actor_id, workspace_id, title, agent_id, encoded, now, now))
        else:
            _owned(db, conversation_id, actor_id, workspace_id)
            db.execute("""
                UPDATE conversations SET title=?,agent_id=?,messages_json=?,updated_at=?
                WHERE conversation_id=? AND actor_id=? AND workspace_id=?
            """, (title, agent_id, encoded, now, conversation_id, actor_id, workspace_id))
        db.commit()
        return get_conversation(conversation_id, actor_id, workspace_id)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def delete_conversation(conversation_id: str, actor_id: str, workspace_id: str) -> bool:
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        _owned(db, conversation_id, actor_id, workspace_id)
        changed = db.execute(
            "DELETE FROM conversations WHERE conversation_id=? AND actor_id=? AND workspace_id=?",
            (conversation_id, actor_id, workspace_id),
        ).rowcount
        db.commit()
        return changed == 1
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
