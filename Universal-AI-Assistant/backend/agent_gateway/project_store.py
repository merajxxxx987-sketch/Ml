"""Private owner/workspace-scoped project workspace and starter templates.

Templates are static, reviewed source files. The API never accepts arbitrary paths
or shell commands; project directories are generated beneath a private root.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ID_RE = re.compile(r"^[0-9a-f]{32}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,59}$")
MAX_FILES = 12
MAX_FILE_BYTES = 64_000

_TEMPLATES = {
    "python-cli": {
        "name": "Python CLI",
        "description": "A minimal Python command-line project.",
        "files": {
            "README.md": "# Python CLI Project\n\nRun with `python main.py`.\n",
            "main.py": 'def main():\n    print("Hello from your UAA project!")\n\n\nif __name__ == "__main__":\n    main()\n',
            ".gitignore": "__pycache__/\n.venv/\n*.py[cod]\n",
        },
    },
    "web-static": {
        "name": "Static Web",
        "description": "A minimal HTML, CSS and JavaScript project.",
        "files": {
            "README.md": "# Static Web Project\n\nOpen `index.html` in a browser.\n",
            "index.html": '<!doctype html>\n<html lang="en">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>UAA Project</title><link rel="stylesheet" href="style.css"></head>\n<body><main><h1>Hello from UAA</h1><p>Your project workspace is ready.</p></main><script src="app.js"></script></body>\n</html>\n',
            "style.css": "body { font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.5; }\nmain { max-width: 48rem; margin: auto; }\n",
            "app.js": 'console.log("UAA project ready");\n',
        },
    },
    "android-kotlin": {
        "name": "Android Kotlin",
        "description": "A starter Kotlin source workspace; Android SDK build runner is not connected yet.",
        "files": {
            "README.md": "# Android Kotlin Starter\n\nSource workspace only. A private Android build worker must be deployed before builds can run.\n",
            "app/src/main/java/com/merajuaa/MainActivity.kt": "package com.merajuaa\n\nclass MainActivity {\n    fun greeting(): String = \"Hello from UAA\"\n}\n",
        },
    },
}

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _db_path() -> str:
    return os.getenv("UAA_PROJECT_DB_PATH", "/data/uaa-projects.sqlite3")

def _root() -> Path:
    root = Path(os.getenv("UAA_PROJECT_ROOT", "/data/projects"))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    resolved = root.resolve(strict=True)
    if not resolved.is_dir():
        raise RuntimeError("project_root_invalid")
    try:
        os.chmod(resolved, 0o700)
    except OSError:
        pass
    return resolved

def _connect() -> sqlite3.Connection:
    raw = _db_path()
    if raw != ":memory:":
        Path(raw).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(raw, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            project_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            name TEXT NOT NULL,
            template_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(actor_id, workspace_id, name)
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS projects_owner_idx ON projects(actor_id, workspace_id, updated_at)")
    if raw != ":memory:":
        try:
            os.chmod(raw, 0o600)
        except OSError:
            pass
    return db

def list_templates() -> list[dict]:
    return [{"id": key, "name": value["name"], "description": value["description"],
             "fileCount": len(value["files"])} for key, value in _TEMPLATES.items()]

def _safe_write(project_dir: Path, relative: str, content: str) -> None:
    parts = relative.split("/")
    if not parts or any(part in ("", ".", "..") or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
        raise ValueError("template_path_invalid")
    if len(content.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError("template_file_too_large")
    target = project_dir.joinpath(*parts)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    parent = target.parent.resolve(strict=True)
    if not parent.is_relative_to(project_dir.resolve(strict=True)):
        raise ValueError("template_path_escape")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(target, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
    except Exception:
        try:
            target.unlink()
        except OSError:
            pass
        raise

def create_project(actor_id: str, workspace_id: str, name: str, template_id: str) -> dict:
    if not isinstance(actor_id, str) or not actor_id or len(actor_id) > 256:
        raise ValueError("actor_invalid")
    if not isinstance(workspace_id, str) or not workspace_id or len(workspace_id) > 256:
        raise ValueError("workspace_invalid")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name.strip()):
        raise ValueError("project_name_invalid")
    name = name.strip()
    template = _TEMPLATES.get(template_id)
    if template is None:
        raise ValueError("template_not_found")
    if len(template["files"]) > MAX_FILES:
        raise ValueError("template_file_limit")
    project_id = uuid.uuid4().hex
    root = _root()
    project_dir = root / project_id
    project_dir.mkdir(mode=0o700)
    try:
        for relative, content in template["files"].items():
            _safe_write(project_dir, relative, content)
        db = _connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO projects(project_id,actor_id,workspace_id,name,template_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (project_id, actor_id, workspace_id, name, template_id, _now(), _now()),
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except sqlite3.IntegrityError as error:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise ValueError("project_name_exists") from error
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise
    return get_project(project_id, actor_id, workspace_id)

def list_projects(actor_id: str, workspace_id: str, limit: int = 50) -> list[dict]:
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("project_limit_invalid")
    db = _connect()
    try:
        rows = db.execute(
            "SELECT project_id, name, template_id, created_at, updated_at FROM projects WHERE actor_id=? AND workspace_id=? ORDER BY updated_at DESC LIMIT ?",
            (actor_id, workspace_id, limit),
        ).fetchall()
        return [{"projectId": row["project_id"], "name": row["name"], "templateId": row["template_id"],
                 "createdAt": row["created_at"], "updatedAt": row["updated_at"]} for row in rows]
    finally:
        db.close()

def get_project(project_id: str, actor_id: str, workspace_id: str) -> dict:
    if not isinstance(project_id, str) or not PROJECT_ID_RE.fullmatch(project_id):
        raise KeyError("project_not_found")
    db = _connect()
    try:
        row = db.execute(
            "SELECT project_id, name, template_id, created_at, updated_at FROM projects WHERE project_id=? AND actor_id=? AND workspace_id=?",
            (project_id, actor_id, workspace_id),
        ).fetchone()
    finally:
        db.close()
    if row is None:
        raise KeyError("project_not_found")
    template = _TEMPLATES[row["template_id"]]
    return {"projectId": row["project_id"], "name": row["name"], "templateId": row["template_id"],
            "templateName": template["name"], "fileCount": len(template["files"]),
            "createdAt": row["created_at"], "updatedAt": row["updated_at"]}


def list_project_files(project_id: str, actor_id: str, workspace_id: str) -> list[dict]:
    project = get_project(project_id, actor_id, workspace_id)
    root = _root()
    project_dir = root / project["projectId"]
    if project_dir.is_symlink() or project_dir.resolve(strict=True).parent != root:
        raise RuntimeError("project_root_escape")
    files = []
    for relative in sorted(_TEMPLATES[project["templateId"]]["files"]):
        target = project_dir.joinpath(*relative.split("/"))
        if target.is_symlink():
            raise RuntimeError("project_file_symlink")
        resolved = target.resolve(strict=True)
        if not resolved.is_relative_to(project_dir.resolve(strict=True)) or not resolved.is_file():
            raise RuntimeError("project_file_invalid")
        size = resolved.stat().st_size
        if size > MAX_FILE_BYTES:
            raise RuntimeError("project_file_too_large")
        files.append({"path": relative, "sizeBytes": size})
    if len(files) > MAX_FILES:
        raise RuntimeError("project_file_limit")
    return files


def read_project_file(project_id: str, actor_id: str, workspace_id: str, relative: str) -> dict:
    project = get_project(project_id, actor_id, workspace_id)
    allowed = _TEMPLATES[project["templateId"]]["files"]
    parts = relative.split("/") if isinstance(relative, str) else []
    if (not parts or any(part in ("", ".", "..") or
            not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts) or
            relative not in allowed):
        raise KeyError("project_file_not_found")
    root = _root()
    project_dir = root / project["projectId"]
    if project_dir.is_symlink() or project_dir.resolve(strict=True).parent != root:
        raise RuntimeError("project_root_escape")
    target = project_dir.joinpath(*parts)
    if target.is_symlink():
        raise KeyError("project_file_not_found")
    resolved = target.resolve(strict=True)
    if not resolved.is_relative_to(project_dir.resolve(strict=True)) or not resolved.is_file():
        raise KeyError("project_file_not_found")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(resolved, flags)
    try:
        with os.fdopen(fd, "rb") as handle:
            content = handle.read(MAX_FILE_BYTES + 1)
    finally:
        pass
    if len(content) > MAX_FILE_BYTES:
        raise RuntimeError("project_file_too_large")
    return {"projectId": project["projectId"], "path": relative,
            "content": content.decode("utf-8", errors="strict"), "sizeBytes": len(content)}


def delete_project(project_id: str, actor_id: str, workspace_id: str) -> bool:
    project = get_project(project_id, actor_id, workspace_id)
    root = _root()
    project_dir = root / project["projectId"]
    if project_dir.parent.resolve(strict=True) != root:
        raise RuntimeError("project_root_escape")
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute(
            "DELETE FROM projects WHERE project_id=? AND actor_id=? AND workspace_id=?",
            (project_id, actor_id, workspace_id),
        )
        db.commit()
        deleted = cursor.rowcount == 1
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    if deleted and project_dir.exists() and not project_dir.is_symlink():
        shutil.rmtree(project_dir)
    return deleted
