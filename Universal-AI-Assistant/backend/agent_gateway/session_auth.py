from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass

from fastapi import HTTPException

import session_store


# JWT IDs are generated with URL-safe Base64; its first character may be '-' or '_'.
_ID = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._:@/-]{0,127}$")


@dataclass(frozen=True)
class SessionPrincipal:
    subject: str
    workspace_id: str
    role: str
    token_id: str


def _decode_segment(segment: str) -> bytes:
    if not isinstance(segment, str) or len(segment) > 8192:
        raise ValueError("Invalid token segment")
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def verify_session_token(token: str, *, now: int | None = None) -> SessionPrincipal:
    """Verify a compact HS256 session JWT issued by the trusted identity service."""
    secret = os.getenv("UAA_SESSION_SIGNING_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Signed session verification is not configured.")
    issuer = os.getenv("UAA_SESSION_ISSUER", "uaa-session-issuer")
    audience = os.getenv("UAA_SESSION_AUDIENCE", "uaa-agent-gateway")
    try:
        if not isinstance(token, str) or len(token) > 16384:
            raise ValueError("Invalid token")
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token")
        header_raw, payload_raw, signature = parts
        header = json.loads(_decode_segment(header_raw))
        claims = json.loads(_decode_segment(payload_raw))
        if not isinstance(header, dict) or header != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("Invalid algorithm")
        signing_input = f"{header_raw}.{payload_raw}".encode("ascii")
        expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_decode_segment(signature), expected):
            raise ValueError("Invalid signature")
        if not isinstance(claims, dict):
            raise ValueError("Invalid claims")
        current = int(time.time()) if now is None else now
        exp, issued = claims.get("exp"), claims.get("iat")
        if type(exp) is not int or type(issued) is not int or exp <= current or issued > current + 30:
            raise ValueError("Expired or invalid time claims")
        if exp - issued > 3600 or current - issued > 3600:
            raise ValueError("Session lifetime exceeded")
        if claims.get("iss") != issuer or claims.get("aud") != audience:
            raise ValueError("Invalid issuer or audience")
        if "nbf" in claims and (type(claims["nbf"]) is not int or claims["nbf"] > current):
            raise ValueError("Token not active")
        subject, workspace, token_id = claims.get("sub"), claims.get("workspace_id"), claims.get("jti")
        role = claims.get("role", "member")
        if not all(isinstance(value, str) and _ID.fullmatch(value) for value in (subject, workspace, token_id)):
            raise ValueError("Missing identity scope")
        if role != "owner" or subject != "owner" or workspace != "personal":
            raise ValueError("Only the single owner identity is accepted")
        try:
            active = session_store.is_session_active(token_id, issued, exp, now=current)
        except Exception as error:
            raise HTTPException(status_code=503, detail="Owner session registry is unavailable.") from error
        if not active:
            raise ValueError("Owner session is unknown or revoked")
        return SessionPrincipal(subject, workspace, role, token_id)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=401, detail="A valid signed user session is required.") from error


def issue_owner_session(*, now: int | None = None, lifetime_seconds: int = 3600) -> str:
    """Issue a short-lived, single-owner session after successful server-side unlock."""
    secret = os.getenv("UAA_SESSION_SIGNING_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Owner session signing is not configured.")
    current = int(time.time()) if now is None else now
    lifetime = max(300, min(int(lifetime_seconds), 3600))
    encode = lambda value: base64.urlsafe_b64encode(
        json.dumps(value, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    header = encode({"alg": "HS256", "typ": "JWT"})
    claims = {
        "iss": os.getenv("UAA_SESSION_ISSUER", "uaa-session-issuer"),
        "aud": os.getenv("UAA_SESSION_AUDIENCE", "uaa-agent-gateway"),
        "sub": "owner",
        "workspace_id": "personal",
        "role": "owner",
        "jti": base64.urlsafe_b64encode(os.urandom(18)).decode("ascii").rstrip("="),
        "iat": current,
        "exp": current + lifetime,
    }
    payload = encode(claims)
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    token = f"{header}.{payload}." + base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
    return token
