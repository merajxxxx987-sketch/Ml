import hashlib
import io
import json
import unittest
import urllib.parse

from mobsf_client import MobSFClient, MobSFError


class FakeMobSFTransport:
    def __init__(self, *, report=None):
        self.calls = []
        self.report = report or {"security_score": 90, "manifest_analysis": {}}

    def __call__(self, method, path, headers, body, content_length, timeout):
        payload = body.read()
        self.calls.append((method, path, headers, payload, content_length, timeout))
        if path == "/api/v1/upload":
            return 200, json.dumps({
                "hash": "a" * 32, "file_name": "sample.apk", "scan_type": "apk"
            }).encode()
        if path == "/api/v1/scan":
            return 200, b'{"status":"completed"}'
        if path == "/api/v1/report_json":
            return 200, json.dumps(self.report).encode()
        raise AssertionError("unexpected endpoint")


class MobSFClientTests(unittest.TestCase):
    def client(self, transport, **kwargs):
        return MobSFClient(
            "https://mobsf.internal", "server-secret",
            allowed_hosts={"mobsf.internal"}, request=transport, **kwargs
        )

    def test_upload_scan_report_is_sequential_and_authenticated(self):
        transport = FakeMobSFTransport()
        payload = b"APK sample bytes"
        result = self.client(transport).scan_apk(
            io.BytesIO(payload), file_name="sample.apk"
        )
        self.assertEqual(result.scan_hash, "a" * 32)
        self.assertEqual(result.sha256, hashlib.sha256(payload).hexdigest())
        self.assertEqual([call[1] for call in transport.calls], [
            "/api/v1/upload", "/api/v1/scan", "/api/v1/report_json"
        ])
        scan_form = urllib.parse.parse_qs(transport.calls[1][3].decode())
        self.assertEqual(scan_form["hash"], ["a" * 32])
        self.assertEqual(scan_form["scan_type"], ["apk"])
        self.assertEqual(scan_form["file_name"], ["sample.apk"])
        self.assertEqual(scan_form["re_scan"], ["0"])
        for call in transport.calls:
            self.assertEqual(call[2]["Authorization"], "server-secret")
            self.assertEqual(call[4], len(call[3]))

    def test_rejects_authorization_header_control_characters(self):
        with self.assertRaises(ValueError):
            MobSFClient(
                "https://mobsf.internal", "secret\\r\\nInjected: yes",
                allowed_hosts={"mobsf.internal"},
            )

    def test_rejects_non_https_and_non_allowlisted_hosts(self):
        with self.assertRaises(ValueError):
            MobSFClient("http://mobsf.internal", "secret",
                        allowed_hosts={"mobsf.internal"})
        with self.assertRaises(ValueError):
            MobSFClient("https://attacker.example", "secret",
                        allowed_hosts={"mobsf.internal"})

    def test_rejects_non_apk_and_upload_over_limit_before_network(self):
        transport = FakeMobSFTransport()
        client = self.client(transport, max_upload_bytes=4)
        with self.assertRaises(ValueError):
            client.scan_apk(io.BytesIO(b"apk"), file_name="source.zip")
        with self.assertRaises(MobSFError):
            client.scan_apk(io.BytesIO(b"12345"), file_name="sample.apk")
        self.assertEqual(transport.calls, [])

    def test_rejects_upload_response_for_different_filename_or_type(self):
        class WrongUpload(FakeMobSFTransport):
            def __call__(self, method, path, headers, body, content_length, timeout):
                body.read()
                if path == "/api/v1/upload":
                    return 200, json.dumps({
                        "hash": "a" * 32, "file_name": "other.apk", "scan_type": "apk"
                    }).encode()
                raise AssertionError("scan must not start after invalid upload response")
        with self.assertRaises(MobSFError):
            self.client(WrongUpload()).scan_apk(
                io.BytesIO(b"apk"), file_name="sample.apk"
            )

    def test_rejects_report_error_or_invalid_json(self):
        class BadReport(FakeMobSFTransport):
            def __call__(self, method, path, headers, body, content_length, timeout):
                body.read()
                if path == "/api/v1/upload":
                    return 200, json.dumps({
                        "hash": "a" * 32, "file_name": "sample.apk", "scan_type": "apk"
                    }).encode()
                if path == "/api/v1/scan":
                    return 200, b'{"status":"completed"}'
                return 200, b'{"error":"analysis failed"}'
        with self.assertRaises(MobSFError):
            self.client(BadReport()).scan_apk(
                io.BytesIO(b"apk"), file_name="sample.apk"
            )

    def test_digest_mismatch_is_rejected_before_upload(self):
        transport = FakeMobSFTransport()
        with self.assertRaises(MobSFError):
            self.client(transport).scan_apk(
                io.BytesIO(b"APK bytes"), file_name="sample.apk",
                expected_sha256="0" * 64,
            )
        self.assertEqual(transport.calls, [])

    def test_oversized_report_is_rejected(self):
        transport = FakeMobSFTransport(report={"report": "x" * 2048})
        client = self.client(transport, max_response_bytes=128)
        with self.assertRaises(MobSFError):
            client.scan_apk(io.BytesIO(b"apk"), file_name="sample.apk")


if __name__ == "__main__":
    unittest.main()
