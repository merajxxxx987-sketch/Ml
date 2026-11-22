"""ArtifactScannerAdapter bridge for a configured MobSF client.

The verdict policy is an explicit trusted-server dependency; MobSF score semantics
must never silently become an approval policy.
"""
from __future__ import annotations

from typing import Callable, Literal, BinaryIO

try:
    from .mobsf_client import MobSFClient
    from .scanner_adapter import ScannerVerdict
except ImportError:
    from mobsf_client import MobSFClient
    from scanner_adapter import ScannerVerdict


class MobSFScannerBackend:
    def __init__(
        self,
        client: MobSFClient,
        *,
        engine_version: str,
        verdict_policy: Callable[[dict], Literal["approved", "rejected"]],
    ):
        if not isinstance(engine_version, str) or not engine_version.strip() or len(engine_version) > 100:
            raise ValueError("a bounded MobSF engine version is required")
        if not callable(verdict_policy):
            raise ValueError("an explicit trusted MobSF verdict policy is required")
        self.client = client
        self.engine_version = engine_version
        self.verdict_policy = verdict_policy

    def scan(self, stream: BinaryIO, *, expected_sha256: str,
             scan_job_id: str) -> ScannerVerdict:
        # The content digest is a stable, non-user-controlled upload filename.
        result = self.client.scan_apk(
            stream, file_name=f"{expected_sha256}.apk",
            expected_sha256=expected_sha256,
        )
        verdict = self.verdict_policy(result.report)
        if verdict not in ("approved", "rejected"):
            raise ValueError("MobSF verdict policy returned an invalid decision")
        return ScannerVerdict(
            verdict, result.sha256, "mobsf", self.engine_version
        )
