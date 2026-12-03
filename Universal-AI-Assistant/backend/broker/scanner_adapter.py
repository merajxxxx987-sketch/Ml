"""Trusted scanner adapter; no client-provided callbacks or executable arguments."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import BinaryIO, Literal, Protocol

try:
    from .artifact_store import Artifact, ArtifactStore, InvalidScanAttestation
except ImportError:  # Support the broker's standalone unittest runner.
    from artifact_store import Artifact, ArtifactStore, InvalidScanAttestation


@dataclass(frozen=True)
class ScannerVerdict:
    result: Literal["approved", "rejected"]
    scanned_sha256: str
    engine_id: str
    engine_version: str


class ScannerBackend(Protocol):
    """Implemented only by trusted server-side scanner integrations."""

    def scan(self, stream: BinaryIO, *, expected_sha256: str,
             scan_job_id: str) -> ScannerVerdict: ...


@dataclass(frozen=True)
class ScanExecution:
    artifact: Artifact
    engine_id: str
    engine_version: str


class ArtifactScannerAdapter:
    """Binds a trusted scanner verdict to one artifact, digest and one-use lease."""

    def __init__(self, store: ArtifactStore, backend: ScannerBackend, *,
                 lease_seconds: int = 300):
        if not 10 <= lease_seconds <= 1800:
            raise ValueError("scan lease must be between 10 and 1800 seconds")
        self.store = store
        self.backend = backend
        self.lease_seconds = lease_seconds

    @staticmethod
    def _validate_verdict(verdict: object, expected_sha256: str) -> ScannerVerdict:
        if not isinstance(verdict, ScannerVerdict):
            raise InvalidScanAttestation("scanner returned an invalid verdict type")
        if verdict.result not in {"approved", "rejected"}:
            raise InvalidScanAttestation("scanner returned an unknown verdict")
        if not isinstance(verdict.scanned_sha256, str) or not re.fullmatch(
                r"[0-9a-f]{64}", verdict.scanned_sha256):
            raise InvalidScanAttestation("scanner did not return a valid measured digest")
        if verdict.scanned_sha256 != expected_sha256:
            raise InvalidScanAttestation("scanner measured a different artifact digest")
        for value in (verdict.engine_id, verdict.engine_version):
            if (not isinstance(value, str) or not value.strip() or len(value) > 100
                    or any(ord(char) < 32 for char in value)):
                raise InvalidScanAttestation("scanner identity/version is invalid")
        return verdict

    def scan(self, *, artifact_id: str, scan_job_id: str) -> ScanExecution:
        lease = self.store.begin_scan(
            artifact_id=artifact_id, scan_job_id=scan_job_id,
            lease_seconds=self.lease_seconds)
        try:
            with self.store.open_for_scanner(
                    artifact_id=artifact_id, scan_job_id=scan_job_id,
                    token=lease.token) as stream:
                verdict = self.backend.scan(
                    stream, expected_sha256=lease.sha256, scan_job_id=scan_job_id)
            verdict = self._validate_verdict(verdict, lease.sha256)
            artifact = self.store.finish_scan(
                artifact_id=artifact_id, scan_job_id=scan_job_id,
                token=lease.token, scanned_sha256=verdict.scanned_sha256,
                result=verdict.result, scanner_engine=verdict.engine_id,
                scanner_version=verdict.engine_version)
            return ScanExecution(artifact, verdict.engine_id, verdict.engine_version)
        except Exception as exc:
            reason = "invalid_attestation" if isinstance(exc, InvalidScanAttestation) else "scanner_error"
            # Cleanup/audit failure must never replace the original scanner failure.
            try:
                self.store.abort_scan(
                    artifact_id=artifact_id, scan_job_id=scan_job_id,
                    token=lease.token, reason=reason)
            except Exception:
                pass
            raise
