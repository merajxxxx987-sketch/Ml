from __future__ import annotations

import base64
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import HTTPException
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import options_to_json
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)


def _config() -> tuple[str, str, str]:
    rp_id = os.getenv("UAA_PASSKEY_RP_ID", "").strip().lower()
    origin = os.getenv("UAA_PASSKEY_ORIGIN", "").strip().rstrip("/")
    rp_name = os.getenv("UAA_PASSKEY_RP_NAME", "Universal AI Assistant").strip()
    android_origin = origin.startswith("android:apk-key-hash:")
    if android_origin:
        valid_origin = bool(re.fullmatch(r"android:apk-key-hash:[A-Za-z0-9_-]{43}", origin))
    else:
        try:
            parsed = urlparse(origin)
            valid_origin = (
                parsed.scheme == "https" and parsed.hostname is not None
                and (parsed.hostname == rp_id or parsed.hostname.endswith("." + rp_id))
                and parsed.port in (None, 443) and not parsed.username
                and not parsed.password and not parsed.path and not parsed.query and not parsed.fragment
            )
        except ValueError:
            valid_origin = False
    valid_rp_id = bool(re.fullmatch(
        r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))+",
        rp_id,
    ))
    if (not valid_rp_id or not valid_origin or len(origin) > 500 or not rp_name or len(rp_name) > 64):
        raise HTTPException(status_code=503, detail="Passkey login is not configured for the private gateway domain and app signing identity yet.")
    return rp_id, origin, rp_name


@contextmanager
def _database():
    raw_path = os.getenv("UAA_AUTH_DB_PATH", "/data/uaa-auth.sqlite3")
    path = Path(raw_path)
    if raw_path != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    connection = sqlite3.connect(raw_path, timeout=10)
    if raw_path != ":memory:":
        try:
            os.chmod(raw_path, 0o600)
        except OSError:
            connection.close()
            raise
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS owner_passkeys (
            credential_id TEXT PRIMARY KEY,
            public_key TEXT NOT NULL,
            sign_count INTEGER NOT NULL DEFAULT 0,
            transports TEXT NOT NULL DEFAULT '[]',
            created_at INTEGER NOT NULL
        )
    """)
    connection.execute("""
        CREATE TRIGGER IF NOT EXISTS owner_passkeys_limit
        BEFORE INSERT ON owner_passkeys
        WHEN (SELECT COUNT(*) FROM owner_passkeys) >= 5
        BEGIN
            SELECT RAISE(ABORT, 'maximum owner passkeys reached');
        END
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS passkey_challenges (
            challenge_id TEXT PRIMARY KEY,
            ceremony TEXT NOT NULL,
            challenge TEXT NOT NULL,
            expires_at INTEGER NOT NULL
        )
    """)
    connection.execute("DELETE FROM passkey_challenges WHERE expires_at <= ?", (int(time.time()),))
    connection.commit()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    if (not isinstance(value, str) or len(value) > 8192 or len(value) % 4 == 1
            or not re.fullmatch(r"[A-Za-z0-9_-]+", value)):
        raise ValueError("Invalid WebAuthn binary value")
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def _save_challenge(ceremony: str, challenge: str) -> str:
    challenge_id = secrets.token_urlsafe(24)
    with _database() as db:
        db.execute(
            "INSERT INTO passkey_challenges(challenge_id, ceremony, challenge, expires_at) VALUES(?,?,?,?)",
            (challenge_id, ceremony, challenge, int(time.time()) + 300),
        )
    return challenge_id


def _consume_challenge(challenge_id: str, ceremony: str) -> bytes:
    if not isinstance(challenge_id, str) or len(challenge_id) > 128:
        raise HTTPException(status_code=400, detail="Passkey challenge is invalid or expired.")
    with _database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT challenge, expires_at FROM passkey_challenges WHERE challenge_id=? AND ceremony=?",
            (challenge_id, ceremony),
        ).fetchone()
        db.execute("DELETE FROM passkey_challenges WHERE challenge_id=?", (challenge_id,))
        db.commit()
    if row is None or int(row["expires_at"]) <= int(time.time()):
        raise HTTPException(status_code=400, detail="Passkey challenge is invalid, expired or already used.")
    try:
        return _b64decode(row["challenge"])
    except Exception as error:
        raise HTTPException(status_code=400, detail="Passkey challenge data is invalid.") from error


def status() -> dict:
    _config()
    with _database() as db:
        count = db.execute("SELECT COUNT(*) AS count FROM owner_passkeys").fetchone()["count"]
    return {"configured": True, "registeredPasskeys": int(count), "maximumPasskeys": 5, "passwordless": True}


def registration_options() -> dict:
    rp_id, _, rp_name = _config()
    with _database() as db:
        rows = db.execute("SELECT credential_id FROM owner_passkeys").fetchall()
    if len(rows) >= 5:
        raise HTTPException(status_code=409, detail="The maximum of five owner passkeys is already registered.")
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name=rp_name,
        user_id=b"uaa-single-owner",
        user_name="owner",
        user_display_name="UAA Owner",
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=_b64decode(row["credential_id"])) for row in rows],
        timeout=300000,
    )
    payload = json.loads(options_to_json(options))
    return {"challengeId": _save_challenge("registration", payload["challenge"]), "options": payload}


def verify_registration(challenge_id: str, credential: dict) -> dict:
    rp_id, origin, _ = _config()
    if not isinstance(credential, dict) or len(json.dumps(credential)) > 65536:
        raise HTTPException(status_code=400, detail="Passkey registration response is invalid.")
    expected = _consume_challenge(challenge_id, "registration")
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
        credential_id = _b64encode(verified.credential_id)
        public_key = _b64encode(verified.credential_public_key)
        transports = credential.get("response", {}).get("transports", [])
        if not isinstance(transports, list):
            transports = []
        transports = [item for item in transports if item in {"internal", "hybrid", "usb", "nfc", "ble"}]
        with _database() as db:
            # Serialize the count-and-insert pair so concurrent enrollment cannot exceed the cap.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT COUNT(*) AS count FROM owner_passkeys").fetchone()["count"]
            if int(existing) >= 5:
                raise HTTPException(status_code=409, detail="The maximum of five owner passkeys is already registered.")
            db.execute(
                "INSERT INTO owner_passkeys(credential_id, public_key, sign_count, transports, created_at) VALUES(?,?,?,?,?)",
                (credential_id, public_key, int(verified.sign_count), json.dumps(transports), int(time.time())),
            )
    except HTTPException:
        raise
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="The passkey is already registered or the owner passkey limit was reached.") from error
    except Exception as error:
        raise HTTPException(status_code=401, detail="Passkey registration could not be verified.") from error
    return {"registered": True, "registeredPasskeys": int(existing) + 1, "maximumPasskeys": 5}


def authentication_options() -> dict:
    rp_id, _, _ = _config()
    with _database() as db:
        rows = db.execute("SELECT credential_id, transports FROM owner_passkeys ORDER BY created_at").fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No owner passkey is registered. Use the Admin command once to enroll one.")
    descriptors = []
    for row in rows:
        try:
            transports = json.loads(row["transports"])
        except (TypeError, ValueError):
            transports = []
        descriptors.append(PublicKeyCredentialDescriptor(
            id=_b64decode(row["credential_id"]),
            transports=transports or None,
        ))
    options = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=descriptors,
        user_verification=UserVerificationRequirement.REQUIRED,
        timeout=300000,
    )
    payload = json.loads(options_to_json(options))
    return {"challengeId": _save_challenge("authentication", payload["challenge"]), "options": payload}


def verify_authentication(challenge_id: str, credential: dict) -> dict:
    rp_id, origin, _ = _config()
    if not isinstance(credential, dict) or len(json.dumps(credential)) > 65536:
        raise HTTPException(status_code=400, detail="Passkey authentication response is invalid.")
    expected = _consume_challenge(challenge_id, "authentication")
    credential_id = credential.get("id")
    if not isinstance(credential_id, str) or len(credential_id) > 2048:
        raise HTTPException(status_code=401, detail="Passkey was not recognized.")
    with _database() as db:
        row = db.execute(
            "SELECT public_key, sign_count FROM owner_passkeys WHERE credential_id=?",
            (credential_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Passkey was not recognized.")
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp_id,
            expected_origin=origin,
            credential_public_key=_b64decode(row["public_key"]),
            credential_current_sign_count=int(row["sign_count"]),
            require_user_verification=True,
        )
        with _database() as db:
            db.execute(
                "UPDATE owner_passkeys SET sign_count=? WHERE credential_id=?",
                (int(verified.new_sign_count), credential_id),
            )
    except Exception as error:
        raise HTTPException(status_code=401, detail="Passkey verification failed.") from error
    return {"authenticated": True}
