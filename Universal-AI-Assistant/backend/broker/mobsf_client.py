"""Fail-closed, server-only MobSF REST client with bounded streaming I/O.

No API key or endpoint configuration belongs in the mobile application.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import re
import ssl
import tempfile
import urllib.parse
import uuid
from dataclasses import dataclass
from typing import BinaryIO, Callable


class MobSFError(RuntimeError):
    """MobSF request, protocol or response validation failed."""


@dataclass(frozen=True)
class MobSFReport:
    scan_hash: str
    file_name: str
    sha256: str
    report: dict


class MobSFClient:
    """Minimal static-analysis client. Uses verified HTTPS and an explicit host allowlist."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        allowed_hosts: set[str],
        max_upload_bytes: int = 256 * 1024 * 1024,
        max_response_bytes: int = 8 * 1024 * 1024,
        timeout_seconds: float = 30.0,
        scan_timeout_seconds: float = 300.0,
        request: Callable | None = None,
    ):
        parsed = urllib.parse.urlsplit(base_url)
        host = (parsed.hostname or "").lower()
        if (parsed.scheme != "https" or not host or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.path not in ("", "/")
                or host not in {item.lower() for item in allowed_hosts}):
            raise ValueError("MobSF URL must be HTTPS on an explicitly allowlisted host")
        if (not isinstance(api_key, str) or not api_key.strip() or len(api_key) > 512
                or any(ord(char) < 33 or ord(char) > 126 for char in api_key)):
            raise ValueError("MobSF API key is required")
        if min(max_upload_bytes, max_response_bytes) <= 0:
            raise ValueError("MobSF size limits must be positive")
        if not 1 <= timeout_seconds <= 120 or not 10 <= scan_timeout_seconds <= 1800:
            raise ValueError("MobSF timeouts are outside safe bounds")
        self.host = host
        self.port = parsed.port or 443
        self.api_key = api_key
        self.max_upload_bytes = max_upload_bytes
        self.max_response_bytes = max_response_bytes
        self.timeout_seconds = timeout_seconds
        self.scan_timeout_seconds = scan_timeout_seconds
        self._request = request or self._https_request

    def _https_request(self, method: str, path: str, headers: dict,
                       body: BinaryIO, content_length: int, timeout: float):
        conn = http.client.HTTPSConnection(
            self.host, self.port, timeout=timeout, context=ssl.create_default_context()
        )
        try:
            conn.putrequest(method, path, skip_accept_encoding=True)
            for name, value in headers.items():
                conn.putheader(name, value)
            conn.putheader("Content-Length", str(content_length))
            conn.endheaders()
            while True:
                chunk = body.read(1024 * 1024)
                if not chunk:
                    break
                conn.send(chunk)
            response = conn.getresponse()
            payload = response.read(self.max_response_bytes + 1)
            return response.status, payload
        finally:
            conn.close()

    def _post(self, path: str, body: BinaryIO, content_length: int,
              content_type: str, *, timeout: float) -> dict:
        status, payload = self._request(
            "POST", path,
            {"Authorization": self.api_key, "Content-Type": content_type,
             "Accept": "application/json", "Connection": "close"},
            body, content_length, timeout,
        )
        if len(payload) > self.max_response_bytes:
            raise MobSFError("MobSF response exceeded configured size limit")
        if status < 200 or status >= 300:
            raise MobSFError(f"MobSF returned HTTP {status}")
        try:
            value = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MobSFError("MobSF returned invalid JSON") from exc
        if not isinstance(value, dict) or "error" in value:
            raise MobSFError("MobSF returned an error or unexpected response")
        return value

    def scan_apk(self, stream: BinaryIO, *, file_name: str, expected_sha256: str | None = None) -> MobSFReport:
        if expected_sha256 is not None and (
                not isinstance(expected_sha256, str)
                or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)):
            raise ValueError("expected artifact SHA-256 must be 64 lowercase hexadecimal characters")
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", file_name)[:120]
        if not safe_name.lower().endswith(".apk") or safe_name in ("", ".apk"):
            raise ValueError("MobSF accepts APK files only")
        boundary = "----UAA" + uuid.uuid4().hex
        prefix = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
            "Content-Type: application/vnd.android.package-archive\r\n\r\n"
        ).encode("ascii")
        suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
        digest = hashlib.sha256()
        size = 0

        # Disk-backed temporary file keeps memory use independent of APK size.
        with tempfile.TemporaryFile(mode="w+b") as multipart:
            multipart.write(prefix)
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                if not isinstance(chunk, (bytes, bytearray)):
                    raise MobSFError("APK stream did not return bytes")
                size += len(chunk)
                if size > self.max_upload_bytes:
                    raise MobSFError("APK exceeds MobSF upload size limit")
                digest.update(chunk)
                multipart.write(chunk)
            if size == 0:
                raise MobSFError("Cannot upload an empty APK")
            multipart.write(suffix)
            length = multipart.tell()
            measured_sha256 = digest.hexdigest()
            if expected_sha256 is not None and measured_sha256 != expected_sha256:
                raise MobSFError("APK stream digest did not match the artifact attestation")
            multipart.seek(0)
            uploaded = self._post(
                "/api/v1/upload", multipart, length,
                f"multipart/form-data; boundary={boundary}",
                timeout=self.timeout_seconds,
            )


        scan_hash = uploaded.get("hash")
        returned_name = uploaded.get("file_name")
        scan_type = uploaded.get("scan_type")
        if (not isinstance(scan_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", scan_hash)
                or returned_name != safe_name or scan_type != "apk"):
            raise MobSFError("MobSF upload response did not attest the expected APK")

        form = urllib.parse.urlencode({
            "hash": scan_hash, "scan_type": "apk",
            "file_name": safe_name, "re_scan": "0",
        }).encode("ascii")
        with tempfile.TemporaryFile(mode="w+b") as body:
            body.write(form)
            body.seek(0)
            self._post("/api/v1/scan", body, len(form),
                       "application/x-www-form-urlencoded",
                       timeout=self.scan_timeout_seconds)

        report_form = urllib.parse.urlencode({"hash": scan_hash}).encode("ascii")
        with tempfile.TemporaryFile(mode="w+b") as body:
            body.write(report_form)
            body.seek(0)
            report = self._post("/api/v1/report_json", body, len(report_form),
                                "application/x-www-form-urlencoded",
                                timeout=self.timeout_seconds)
        return MobSFReport(scan_hash, safe_name, measured_sha256, report)
