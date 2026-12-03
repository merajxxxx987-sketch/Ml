"""Trusted workspace membership checks for a future authenticated gateway.

This module does not verify tokens. Callers must obtain VerifiedPrincipal only
from a configured signed-session verifier after checking issuer, audience,
signature, expiry and revocation. Never construct it from request JSON/headers.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal, Protocol

Role = Literal["owner", "admin", "member"]
ROLE_LEVEL = {"member": 1, "admin": 2, "owner": 3}


class ACLDenied(PermissionError):
    """The verified principal lacks the required workspace permission."""


class WorkspaceNotFound(LookupError):
    pass


@dataclass(frozen=True)
class VerifiedPrincipal:
    """Identity claims emitted by a trusted session verifier, never by a client."""
    subject: str
    issuer: str
    audience: str
    session_id: str
    expires_at: datetime


class SessionVerifier(Protocol):
    """Adapter contract for an OIDC/JWT verifier configured by the operator."""
    def verify(self, bearer_token: str) -> VerifiedPrincipal: ...


def _required(value: object, label: str, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"valid {label} is required")
    if any(ord(char) < 32 for char in value):
        raise ValueError(f"invalid {label}")
    return value


def _assert_live(principal: VerifiedPrincipal) -> None:
    if not isinstance(principal, VerifiedPrincipal):
        raise ACLDenied("a verified session principal is required")
    _required(principal.subject, "subject")
    _required(principal.issuer, "issuer")
    _required(principal.audience, "audience")
    _required(principal.session_id, "session ID")
    if not isinstance(principal.expires_at, datetime):
        raise ACLDenied("session expiry is invalid")
    expiry = principal.expires_at
    if expiry.tzinfo is None:
        raise ACLDenied("session expiry must include a timezone")
    if expiry <= datetime.now(timezone.utc):
        raise ACLDenied("session has expired")


class WorkspaceACL:
    """SQLite ACL. Membership and role are always read from server-side storage."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        # Each ACL operation opens a fresh SQLite connection; plain :memory:
        # databases would silently create a different empty database per call.
        if self.database == ":memory:":
            raise ValueError("WorkspaceACL requires a file-backed SQLite database")
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS workspace_members (
                    workspace_id TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('owner','admin','member')),
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(workspace_id, subject_id),
                    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS workspace_members_subject_idx ON workspace_members(subject_id, workspace_id)")
        os.chmod(self.database, 0o600)

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=10, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = self._connect()
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_workspace(self, owner: VerifiedPrincipal, workspace_id: str) -> None:
        """Trusted onboarding only: first owner is derived from verified subject."""
        _assert_live(owner)
        workspace_id = _required(workspace_id, "workspace ID")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO workspaces(workspace_id, created_at) VALUES(?,?)",
                       (workspace_id, self._now()))
            db.execute("""
                INSERT INTO workspace_members(workspace_id, subject_id, role, created_at)
                VALUES(?,?, 'owner', ?)
            """, (workspace_id, owner.subject, self._now()))
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def role_for(self, principal: VerifiedPrincipal, workspace_id: str) -> Role | None:
        _assert_live(principal)
        workspace_id = _required(workspace_id, "workspace ID")
        db = self._connect()
        try:
            row = db.execute("""
                SELECT role FROM workspace_members WHERE workspace_id=? AND subject_id=?
            """, (workspace_id, principal.subject)).fetchone()
            return row["role"] if row else None
        finally:
            db.close()

    def require_access(self, principal: VerifiedPrincipal, workspace_id: str,
                       minimum_role: Role = "member") -> Role:
        if minimum_role not in ROLE_LEVEL:
            raise ValueError("unknown workspace role")
        role = self.role_for(principal, workspace_id)
        if role is None or ROLE_LEVEL[role] < ROLE_LEVEL[minimum_role]:
            raise ACLDenied("workspace membership or required role is missing")
        return role

    def grant_member(self, actor: VerifiedPrincipal, workspace_id: str,
                     subject_id: str, role: Role = "member") -> None:
        _assert_live(actor)
        workspace_id = _required(workspace_id, "workspace ID")
        subject_id = _required(subject_id, "member subject")
        if role not in ROLE_LEVEL:
            raise ValueError("unknown workspace role")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            actor_row = db.execute("""
                SELECT role FROM workspace_members WHERE workspace_id=? AND subject_id=?
            """, (workspace_id, actor.subject)).fetchone()
            actor_role = actor_row["role"] if actor_row else None
            if actor_role not in {"owner", "admin"}:
                raise ACLDenied("workspace owner or admin role is required")
            if actor_role != "owner" and role != "member":
                raise ACLDenied("only the owner may grant owner or admin roles")
            existing = db.execute("""
                SELECT role FROM workspace_members WHERE workspace_id=? AND subject_id=?
            """, (workspace_id, subject_id)).fetchone()
            if existing is not None:
                if existing["role"] == "owner" and role != "owner":
                    raise ACLDenied("workspace ownership cannot be changed through member grants")
                if actor_role != "owner" and existing["role"] == "admin":
                    raise ACLDenied("an admin cannot change another admin's role")
            db.execute("""
                INSERT INTO workspace_members(workspace_id, subject_id, role, created_at)
                VALUES(?,?,?,?)
                ON CONFLICT(workspace_id, subject_id) DO UPDATE SET role=excluded.role
            """, (workspace_id, subject_id, role, self._now()))
            db.commit()
        finally:
            db.close()

    def revoke_member(self, actor: VerifiedPrincipal, workspace_id: str,
                      subject_id: str) -> bool:
        _assert_live(actor)
        workspace_id = _required(workspace_id, "workspace ID")
        subject_id = _required(subject_id, "member subject")
        _assert_live(actor)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            actor_row = db.execute("""
                SELECT role FROM workspace_members WHERE workspace_id=? AND subject_id=?
            """, (workspace_id, actor.subject)).fetchone()
            actor_role = actor_row["role"] if actor_row else None
            if actor_role not in {"owner", "admin"}:
                raise ACLDenied("workspace owner or admin role is required")
            target = db.execute("""
                SELECT role FROM workspace_members WHERE workspace_id=? AND subject_id=?
            """, (workspace_id, subject_id)).fetchone()
            if target is None:
                return False
            if target["role"] == "owner":
                raise ACLDenied("workspace ownership must be transferred, not revoked")
            if actor_role != "owner" and target["role"] == "admin":
                raise ACLDenied("an admin cannot revoke another admin")
            db.execute("DELETE FROM workspace_members WHERE workspace_id=? AND subject_id=?",
                       (workspace_id, subject_id))
            db.commit()
            return True
        finally:
            db.close()
