from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

import app
import session_store


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


class DeviceLockRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.secret = "test-device-lock-session-signing-secret-32-bytes"
        self.env = patch.dict(os.environ, {
            "UAA_DEVICE_LOCK_DB_PATH": str(Path(self.temp.name) / "device-lock.sqlite3"),
            "UAA_SESSION_DB_PATH": str(Path(self.temp.name) / "sessions.sqlite3"),
            "UAA_SESSION_SIGNING_SECRET": self.secret,
            "UAA_SESSION_ISSUER": "uaa-session-issuer",
            "UAA_SESSION_AUDIENCE": "uaa-agent-gateway",
            "UAA_ALLOW_LEGACY_GATEWAY_TOKEN": "false",
        }, clear=True)
        self.env.start()
        self.client = TestClient(app.app)
        now = int(time.time())
        claims = {
            "iss": "uaa-session-issuer", "aud": "uaa-agent-gateway",
            "sub": "owner", "workspace_id": "personal", "role": "owner",
            "jti": "device-lock-test-session", "iat": now, "exp": now + 900,
        }
        encode = lambda value: b64(json.dumps(value, separators=(",", ":")).encode())
        header, payload = encode({"alg": "HS256", "typ": "JWT"}), encode(claims)
        signing = f"{header}.{payload}"
        signature = b64(hmac.new(self.secret.encode(), signing.encode(), hashlib.sha256).digest())
        session_store.register_session(claims["jti"], claims["iat"], claims["exp"])
        self.owner_headers = {"Authorization": f"Bearer {signing}.{signature}"}
        self.device_id = "a" * 32
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public_der = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()

    def sign(self, message: str) -> str:
        return b64(self.key.sign(message.encode(), ec.ECDSA(hashes.SHA256())))

    def enroll(self):
        start = self.client.post(
            "/v1/admin/device-lock/registration/challenge",
            headers=self.owner_headers, json={"deviceId": self.device_id},
        )
        self.assertEqual(start.status_code, 200, start.text)
        verify = self.client.post(
            "/v1/admin/device-lock/registration/verify",
            headers=self.owner_headers,
            json={
                "deviceId": self.device_id,
                "challengeId": start.json()["challengeId"],
                "publicKey": b64(self.public_der),
                "signature": self.sign(start.json()["message"]),
            },
        )
        self.assertEqual(verify.status_code, 200, verify.text)

    def test_registration_requires_owner_session_and_authentication_is_passwordless(self):
        denied = self.client.post(
            "/v1/admin/device-lock/registration/challenge",
            json={"deviceId": self.device_id},
        )
        self.assertEqual(denied.status_code, 401)
        self.enroll()
        challenge = self.client.post(
            "/v1/admin/device-lock/authentication/challenge",
            json={"deviceId": self.device_id},
        )
        self.assertEqual(challenge.status_code, 200, challenge.text)
        verified = self.client.post(
            "/v1/admin/device-lock/authentication/verify",
            json={
                "deviceId": self.device_id,
                "challengeId": challenge.json()["challengeId"],
                "signature": self.sign(challenge.json()["message"]),
            },
        )
        self.assertEqual(verified.status_code, 200, verified.text)
        token = verified.json()["accessToken"]
        agents = self.client.get("/v1/agents", headers={"Authorization": "Bearer " + token})
        self.assertEqual(agents.status_code, 200)
        self.assertEqual(len(agents.json()["agents"]), 9)

    def test_bad_signature_and_replayed_challenge_fail_closed(self):
        self.enroll()
        challenge = self.client.post(
            "/v1/admin/device-lock/authentication/challenge",
            json={"deviceId": self.device_id},
        ).json()
        bad = self.client.post(
            "/v1/admin/device-lock/authentication/verify",
            json={"deviceId": self.device_id, "challengeId": challenge["challengeId"], "signature": b64(b"bad")},
        )
        self.assertEqual(bad.status_code, 401)
        valid = self.client.post(
            "/v1/admin/device-lock/authentication/verify",
            json={
                "deviceId": self.device_id, "challengeId": challenge["challengeId"],
                "signature": self.sign(challenge["message"]),
            },
        )
        self.assertEqual(valid.status_code, 200)
        replay = self.client.post(
            "/v1/admin/device-lock/authentication/verify",
            json={
                "deviceId": self.device_id, "challengeId": challenge["challengeId"],
                "signature": self.sign(challenge["message"]),
            },
        )
        self.assertEqual(replay.status_code, 401)

    def test_owner_can_list_and_revoke_registered_devices(self):
        self.enroll()
        listing = self.client.get("/v1/admin/device-lock/devices", headers=self.owner_headers)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()["devices"]), 1)
        revoked = self.client.delete(
            "/v1/admin/device-lock/devices/" + self.device_id, headers=self.owner_headers
        )
        self.assertEqual(revoked.status_code, 200)
        challenge = self.client.post(
            "/v1/admin/device-lock/authentication/challenge",
            json={"deviceId": self.device_id},
        )
        self.assertEqual(challenge.status_code, 401)

    def test_authentication_attempts_are_rate_limited_persistently(self):
        self.enroll()
        for _ in range(10):
            response = self.client.post(
                "/v1/admin/device-lock/authentication/challenge",
                json={"deviceId": self.device_id},
            )
            self.assertEqual(response.status_code, 200, response.text)
        limited = self.client.post(
            "/v1/admin/device-lock/authentication/challenge",
            json={"deviceId": self.device_id},
        )
        self.assertEqual(limited.status_code, 429)


if __name__ == "__main__":
    unittest.main()
