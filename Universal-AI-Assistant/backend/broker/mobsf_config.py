"""Server-only MobSF configuration and trusted scanner composition.

Environment variables are read only by trusted backend processes. Never mirror
these settings into mobile configuration or diagnostic output.
"""
from __future__ import annotations

import os
from collections.abc import Mapping, Callable
from typing import Literal

try:
    from .artifact_store import ArtifactStore
    from .mobsf_backend import MobSFScannerBackend
    from .mobsf_client import MobSFClient
    from .scanner_adapter import ArtifactScannerAdapter
except ImportError:
    from artifact_store import ArtifactStore
    from mobsf_backend import MobSFScannerBackend
    from mobsf_client import MobSFClient
    from scanner_adapter import ArtifactScannerAdapter


class MobSFConfigurationError(RuntimeError):
    """Required server-side MobSF configuration is missing or unsafe."""


def load_mobsf_verdict_policy(
    environ: Mapping[str, str] | None = None,
) -> Callable[[dict], Literal["approved", "rejected"]]:
    """Load an operator-installed policy callable; never infer approval from a score."""
    import importlib
    import re

    values = os.environ if environ is None else environ
    target = values.get("MOBSF_VERDICT_POLICY", "").strip()
    if not target or len(target) > 240 or ":" not in target:
        raise MobSFConfigurationError(
            "A trusted MOBSF_VERDICT_POLICY module:function is required"
        )
    module_name, function_name = target.split(":", 1)
    identifier = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\\.[A-Za-z_][A-Za-z0-9_]*)*$")
    if not identifier.fullmatch(module_name) or not re.fullmatch(
            r"^[A-Za-z_][A-Za-z0-9_]*$", function_name):
        raise MobSFConfigurationError("MobSF verdict policy reference is invalid")
    try:
        policy = getattr(importlib.import_module(module_name), function_name)
    except (ImportError, AttributeError) as exc:
        raise MobSFConfigurationError(
            "Configured MobSF verdict policy could not be loaded"
        ) from exc
    if not callable(policy):
        raise MobSFConfigurationError("Configured MobSF verdict policy is not callable")
    return policy


def build_mobsf_scanner(
    *,
    verdict_policy: Callable[[dict], Literal["approved", "rejected"]],
    environ: Mapping[str, str] | None = None,
) -> MobSFScannerBackend:
    """Build a scanner backend from private server environment configuration."""
    values = os.environ if environ is None else environ
    base_url = values.get("MOBSF_BASE_URL", "").strip()
    api_key = values.get("MOBSF_API_KEY", "")
    raw_hosts = values.get("MOBSF_ALLOWED_HOSTS", "")
    engine_version = values.get("MOBSF_ENGINE_VERSION", "").strip()
    if not base_url or not api_key or not raw_hosts or not engine_version:
        raise MobSFConfigurationError(
            "MobSF server configuration is incomplete; required settings are not exposed"
        )
    allowed_hosts = {
        host.strip().lower() for host in raw_hosts.split(",") if host.strip()
    }
    if not allowed_hosts or any(
        host == "*" or "/" in host or "://" in host or "@" in host
        for host in allowed_hosts
    ):
        raise MobSFConfigurationError("MobSF host allowlist is invalid")
    try:
        client = MobSFClient(
            base_url,
            api_key,
            allowed_hosts=allowed_hosts,
            max_upload_bytes=int(values.get("MOBSF_MAX_UPLOAD_BYTES", str(256 * 1024 * 1024))),
            max_response_bytes=int(values.get("MOBSF_MAX_RESPONSE_BYTES", str(8 * 1024 * 1024))),
            timeout_seconds=float(values.get("MOBSF_TIMEOUT_SECONDS", "30")),
            scan_timeout_seconds=float(values.get("MOBSF_SCAN_TIMEOUT_SECONDS", "300")),
        )
        return MobSFScannerBackend(
            client, engine_version=engine_version, verdict_policy=verdict_policy
        )
    except (TypeError, ValueError) as exc:
        raise MobSFConfigurationError(
            "MobSF server configuration failed validation"
        ) from exc


def build_artifact_scanner(
    store: ArtifactStore,
    *,
    verdict_policy: Callable[[dict], Literal["approved", "rejected"]],
    environ: Mapping[str, str] | None = None,
    lease_seconds: int = 300,
) -> ArtifactScannerAdapter:
    """Compose the artifact lease adapter with a server-configured MobSF backend."""
    backend = build_mobsf_scanner(verdict_policy=verdict_policy, environ=environ)
    return ArtifactScannerAdapter(store, backend, lease_seconds=lease_seconds)
