from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

_DEVICE_ID = re.compile(r"^[a-f0-9]{32}$")
_B64URL = re.compile(r"^[A-Za-z0-9_-]+$")
_PREFIX = "uaa-device-lock:v1"
_CHALLENGE_TTL = 120
_MAX_DEVICES = 5
_RATE_WINDOW = 900
_RATE_LIMIT = 10


class DeviceLockError(ValueError):
    pass


class DeviceLockRateLimited(DeviceLockError):
    pass


def _db_path() -> Path:
    return Path(os.getenv("UAA_DEVICE_LOCK_DB_PATH", "/data/uaa-device-lock.sqlite3"))


def _connect():
    if os.getenv('UAA_DATABASE_URL', '').strip():
        return _postgres_connect()
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=5000")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS device_lock_devices (
            device_id TEXT PRIMARY KEY,
            public_key_der BLOB NOT NULL,
            created_at INTEGER NOT NULL,
            last_used_at INTEGER,
            revoked_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS device_lock_challenges (
            challenge_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            purpose TEXT NOT NULL CHECK(purpose IN ('register','authenticate')),
            challenge BLOB NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            public_key_der BLOB
        );
        CREATE INDEX IF NOT EXISTS device_lock_challenge_expiry
            ON device_lock_challenges(expires_at);
        CREATE TABLE IF NOT EXISTS device_lock_attempts (
            client_key TEXT PRIMARY KEY,
            window_started INTEGER NOT NULL,
            attempts INTEGER NOT NULL
        );
        """
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return db


def _validate_device_id(device_id: str) -> str:
    if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
        raise DeviceLockError("Invalid device identifier.")
    return device_id


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value: str, *, maximum: int = 4096) -> bytes:
    if not isinstance(value, str) or not value or len(value) > maximum or not _B64URL.fullmatch(value):
        raise DeviceLockError("Invalid encoded device-lock value.")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as error:
        raise DeviceLockError("Invalid encoded device-lock value.") from error
    if _encode(raw) != value:
        raise DeviceLockError("Non-canonical device-lock encoding.")
    return raw


def _message(purpose: str, challenge_id: str, device_id: str, challenge: bytes) -> str:
    return f"{_PREFIX}|{purpose}|{challenge_id}|{device_id}|{_encode(challenge)}"


def _load_public_key(encoded: str):
    der = _decode(encoded)
    try:
        key = serialization.load_der_public_key(der)
    except (ValueError, TypeError) as error:
        raise DeviceLockError("Invalid device public key.") from error
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise DeviceLockError("Only P-256 device keys are accepted.")
    return der, key


def _verify(public_key, message: str, signature_b64: str) -> None:
    signature = _decode(signature_b64, maximum=1024)
    try:
        public_key.verify(signature, message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as error:
        raise DeviceLockError("Device-lock signature was not accepted.") from error


def _create_challenge(device_id: str, purpose: str, public_key_der: bytes | None = None) -> dict:
    _validate_device_id(device_id)
    now = int(time.time())
    challenge_id = secrets.token_hex(16)
    challenge = secrets.token_bytes(32)
    expires = now + _CHALLENGE_TTL
    db = _connect()
    try:
        db.execute("DELETE FROM device_lock_challenges WHERE expires_at <= ?", (now,))
        db.execute(
            """INSERT INTO device_lock_challenges
               (challenge_id, device_id, purpose, challenge, created_at, expires_at, public_key_der)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (challenge_id, device_id, purpose, challenge, now, expires, public_key_der),
        )
    finally:
        db.close()
    return {
        "challengeId": challenge_id,
        "deviceId": device_id,
        "message": _message(purpose, challenge_id, device_id, challenge),
        "expiresIn": _CHALLENGE_TTL,
    }


def create_registration_challenge(device_id: str) -> dict:
    return _create_challenge(device_id, "register")


def create_authentication_challenge(device_id: str, client_key: str) -> dict:
    _validate_device_id(device_id)
    now = int(time.time())
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        device = db.execute(
            "SELECT device_id FROM device_lock_devices WHERE device_id=? AND revoked_at IS NULL",
            (device_id,),
        ).fetchone()
        if not device:
            raise DeviceLockError("This device is not enrolled or has been revoked.")
        row = db.execute(
            "SELECT window_started, attempts FROM device_lock_attempts WHERE client_key=?",
            (client_key,),
        ).fetchone()
        if row and now - int(row["window_started"]) < _RATE_WINDOW and int(row["attempts"]) >= _RATE_LIMIT:
            raise DeviceLockRateLimited("Too many device authentication attempts. Try again later.")
        if row and now - int(row["window_started"]) < _RATE_WINDOW:
            db.execute("UPDATE device_lock_attempts SET attempts=attempts+1 WHERE client_key=?", (client_key,))
        else:
            db.execute(
                """INSERT INTO device_lock_attempts(client_key,window_started,attempts)
                   VALUES(?,?,1) ON CONFLICT(client_key) DO UPDATE SET
                   window_started=excluded.window_started, attempts=excluded.attempts""",
                (client_key, now),
            )
        db.commit()
    finally:
        db.close()
    return _create_challenge(device_id, "authenticate")


def _take_challenge(db: sqlite3.Connection, challenge_id: str, device_id: str, purpose: str):
    if not isinstance(challenge_id, str) or not re.fullmatch(r"[a-f0-9]{32}", challenge_id):
        raise DeviceLockError("Invalid challenge identifier.")
    row = db.execute(
        """SELECT * FROM device_lock_challenges
           WHERE challenge_id=? AND device_id=? AND purpose=? AND expires_at>?""",
        (challenge_id, device_id, purpose, int(time.time())),
    ).fetchone()
    if not row:
        raise DeviceLockError("Challenge is missing, expired, or already used.")
    return row


def verify_registration(challenge_id: str, device_id: str, public_key_b64: str, signature_b64: str) -> dict:
    _validate_device_id(device_id)
    public_key_der, public_key = _load_public_key(public_key_b64)
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = _take_challenge(db, challenge_id, device_id, "register")
        _verify(public_key, _message("register", challenge_id, device_id, bytes(row["challenge"])), signature_b64)
        count = db.execute(
            "SELECT COUNT(*) AS total FROM device_lock_devices WHERE revoked_at IS NULL"
        ).fetchone()["total"]
        existing = db.execute(
            "SELECT device_id FROM device_lock_devices WHERE device_id=?", (device_id,)
        ).fetchone()
        if not existing and int(count) >= _MAX_DEVICES:
            raise DeviceLockError("The maximum number of owner devices is already enrolled.")
        now = int(time.time())
        db.execute(
            """INSERT INTO device_lock_devices(device_id,public_key_der,created_at,last_used_at,revoked_at)
               VALUES(?,?,?,?,NULL)
               ON CONFLICT(device_id) DO UPDATE SET public_key_der=excluded.public_key_der,
               created_at=excluded.created_at,last_used_at=excluded.last_used_at,revoked_at=NULL""",
            (device_id, public_key_der, now, now),
        )
        consumed = db.execute(
            "DELETE FROM device_lock_challenges WHERE challenge_id=? AND expires_at>?",
            (challenge_id, now),
        ).rowcount
        if consumed != 1:
            raise DeviceLockError("Challenge has already been consumed.")
        db.commit()
        return {"registered": True, "deviceId": device_id, "maximumDevices": _MAX_DEVICES}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def verify_authentication(challenge_id: str, device_id: str, signature_b64: str) -> dict:
    _validate_device_id(device_id)
    db = _connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        row = _take_challenge(db, challenge_id, device_id, "authenticate")
        device = db.execute(
            "SELECT public_key_der FROM device_lock_devices WHERE device_id=? AND revoked_at IS NULL",
            (device_id,),
        ).fetchone()
        if not device:
            raise DeviceLockError("This device has been revoked.")
        public_key = serialization.load_der_public_key(bytes(device["public_key_der"]))
        if not isinstance(public_key, ec.EllipticCurvePublicKey) or not isinstance(public_key.curve, ec.SECP256R1):
            raise DeviceLockError("Stored device key is invalid.")
        _verify(public_key, _message("authenticate", challenge_id, device_id, bytes(row["challenge"])), signature_b64)
        now = int(time.time())
        consumed = db.execute(
            "DELETE FROM device_lock_challenges WHERE challenge_id=? AND expires_at>?",
            (challenge_id, now),
        ).rowcount
        if consumed != 1:
            raise DeviceLockError("Challenge has already been consumed.")
        db.execute("UPDATE device_lock_devices SET last_used_at=? WHERE device_id=?", (now, device_id))
        db.commit()
        return {"authenticated": True, "deviceId": device_id}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def list_devices() -> dict:
    db = _connect()
    try:
        rows = db.execute(
            """SELECT device_id,created_at,last_used_at,revoked_at
               FROM device_lock_devices ORDER BY created_at DESC"""
        ).fetchall()
        return {"devices": [
            {"deviceId": row["device_id"], "createdAt": row["created_at"],
             "lastUsedAt": row["last_used_at"], "revoked": row["revoked_at"] is not None}
            for row in rows
        ], "maximumDevices": _MAX_DEVICES}
    finally:
        db.close()


def revoke_device(device_id: str) -> dict:
    _validate_device_id(device_id)
    db = _connect()
    try:
        result = db.execute(
            "UPDATE device_lock_devices SET revoked_at=? WHERE device_id=? AND revoked_at IS NULL",
            (int(time.time()), device_id),
        )
        if result.rowcount != 1:
            raise DeviceLockError("Enrolled device was not found.")
        db.execute("DELETE FROM device_lock_challenges WHERE device_id=?", (device_id,))
        return {"deviceId": device_id, "revoked": True}
    finally:
        db.close()


class _PostgresDeviceLockConnection:
    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql, parameters=()):
        if sql.strip() == "BEGIN IMMEDIATE":
            self._connection.execute("BEGIN")
            return self._connection.execute("SELECT pg_advisory_xact_lock(hashtext('uaa-device-lock'))")
        normalized = sql.replace("?", "%s")
        return self._connection.execute(normalized, parameters)

    def close(self):
        return self._connection.close()

    def commit(self):
        return self._connection.commit()

    def rollback(self):
        return self._connection.rollback()


def _postgres_connect():
    import psycopg
    from psycopg.rows import dict_row

    dsn = os.getenv("UAA_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise RuntimeError("UAA_DATABASE_URL must be a PostgreSQL connection URL.")
    db = psycopg.connect(dsn, connect_timeout=5, autocommit=True, row_factory=dict_row)
    db.execute("CREATE TABLE IF NOT EXISTS device_lock_devices (device_id TEXT PRIMARY KEY, public_key_der BYTEA NOT NULL, created_at BIGINT NOT NULL, last_used_at BIGINT, revoked_at BIGINT)")
    db.execute("CREATE TABLE IF NOT EXISTS device_lock_challenges (challenge_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, purpose TEXT NOT NULL CHECK(purpose IN ('register','authenticate')), challenge BYTEA NOT NULL, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL, public_key_der BYTEA)")
    db.execute("CREATE INDEX IF NOT EXISTS device_lock_challenge_expiry ON device_lock_challenges(expires_at)")
    db.execute("CREATE TABLE IF NOT EXISTS device_lock_attempts (client_key TEXT PRIMARY KEY, window_started BIGINT NOT NULL, attempts INTEGER NOT NULL)")
    return _PostgresDeviceLockConnection(db)
