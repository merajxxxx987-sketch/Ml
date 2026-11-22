from __future__ import annotations

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

import device_lock_auth as auth


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


class DeviceLockAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UAA_DEVICE_LOCK_DB_PATH": str(Path(self.temp.name) / "private" / "devices.sqlite3")})
        self.env.start()
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.public_der = self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.public_b64 = b64(self.public_der)
        self.device_id = "a" * 32

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def sign(self, message: str) -> str:
        return b64(self.key.sign(message.encode("utf-8"), ec.ECDSA(hashes.SHA256())))

    def enroll(self, device_id: str | None = None):
        device_id = device_id or self.device_id
        challenge = auth.create_registration_challenge(device_id)
        signature = self.sign(challenge["message"])
        return auth.verify_registration(challenge["challengeId"], device_id, self.public_b64, signature)

    def test_registration_and_authentication_issue_single_use_challenges(self):
        self.enroll()
        challenge = auth.create_authentication_challenge(self.device_id, "test-client")
        result = auth.verify_authentication(challenge["challengeId"], self.device_id, self.sign(challenge["message"]))
        self.assertTrue(result["authenticated"])
        with self.assertRaisesRegex(auth.DeviceLockError, "missing, expired, or already used"):
            auth.verify_authentication(challenge["challengeId"], self.device_id, self.sign(challenge["message"]))

    def test_bad_signature_does_not_enroll_or_consume_challenge(self):
        challenge = auth.create_registration_challenge(self.device_id)
        with self.assertRaisesRegex(auth.DeviceLockError, "signature"):
            auth.verify_registration(challenge["challengeId"], self.device_id, self.public_b64, b64(b"invalid"))
        # The legitimate signature can still complete the unconsumed ceremony.
        result = auth.verify_registration(challenge["challengeId"], self.device_id, self.public_b64, self.sign(challenge["message"]))
        self.assertTrue(result["registered"])

    def test_unknown_and_revoked_devices_cannot_authenticate(self):
        with self.assertRaisesRegex(auth.DeviceLockError, "not enrolled"):
            auth.create_authentication_challenge(self.device_id, "test-client")
        self.enroll()
        auth.revoke_device(self.device_id)
        with self.assertRaisesRegex(auth.DeviceLockError, "not enrolled"):
            auth.create_authentication_challenge(self.device_id, "test-client")

    def test_registration_is_bound_to_device_and_purpose(self):
        challenge = auth.create_registration_challenge(self.device_id)
        with self.assertRaisesRegex(auth.DeviceLockError, "missing, expired, or already used"):
            auth.verify_registration(challenge["challengeId"], "b" * 32, self.public_b64, self.sign(challenge["message"]))
        with self.assertRaisesRegex(auth.DeviceLockError, "missing, expired, or already used"):
            auth.verify_authentication(challenge["challengeId"], self.device_id, self.sign(challenge["message"]))

    def test_only_p256_public_keys_are_accepted(self):
        other = ec.generate_private_key(ec.SECP384R1())
        der = other.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        challenge = auth.create_registration_challenge(self.device_id)
        with self.assertRaisesRegex(auth.DeviceLockError, "Only P-256"):
            auth.verify_registration(challenge["challengeId"], self.device_id, b64(der), b64(b"bad"))

    def test_device_identifier_and_noncanonical_encoding_are_rejected(self):
        with self.assertRaisesRegex(auth.DeviceLockError, "identifier"):
            auth.create_registration_challenge("../etc/passwd")
        with self.assertRaisesRegex(auth.DeviceLockError, "encoded"):
            auth._decode("not+base64")
        with self.assertRaisesRegex(auth.DeviceLockError, "canonical"):
            auth._decode("YQ==")

    def test_device_list_and_revocation_are_owner_operations(self):
        self.enroll()
        devices = auth.list_devices()["devices"]
        self.assertEqual(len(devices), 1)
        self.assertFalse(devices[0]["revoked"])
        self.assertTrue(auth.revoke_device(self.device_id)["revoked"])
        self.assertTrue(auth.list_devices()["devices"][0]["revoked"])


if __name__ == "__main__":
    unittest.main()
