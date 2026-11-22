from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import session_auth


class SessionAuthBase64UrlIdTests(unittest.TestCase):
    def test_issued_session_accepts_base64url_ids_starting_with_dash_or_underscore(self):
        secret = "test-session-signing-secret-at-least-32-bytes"
        with tempfile.TemporaryDirectory() as directory:
            for first_byte, expected_prefix in ((0xFB, "-"), (0xFF, "_")):
                with self.subTest(expected_prefix=expected_prefix):
                    with patch.dict(os.environ, {
                        "UAA_SESSION_SIGNING_SECRET": secret,
                        "UAA_SESSION_DB_PATH": str(Path(directory) / f"{expected_prefix == '-'}.sqlite3"),
                    }, clear=True):
                        with patch.object(session_auth.os, "urandom", return_value=bytes([first_byte]) + b"\x00" * 17):
                            token = session_auth.issue_owner_session()
                        claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
                        self.assertTrue(claims["jti"].startswith(expected_prefix))
                        principal = session_auth.verify_session_token(token)
                        self.assertEqual(principal.token_id, claims["jti"])


if __name__ == "__main__":
    unittest.main()
