"""Readiness probe for managed PostgreSQL + private S3-compatible artifact storage.

Uses a random, short-lived canary object and never prints connection credentials.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import uuid
from pathlib import Path

try:
    from .artifact_store import ArtifactStore
    from .job_store import JobStore
    from .retention_scheduler import RetentionScheduler
    from .audit_log import _postgres_url, psycopg
except ImportError:
    from artifact_store import ArtifactStore
    from job_store import JobStore
    from retention_scheduler import RetentionScheduler
    from audit_log import _postgres_url, psycopg


def probe_object_storage(client, bucket: str) -> dict:
    key = "uaa-preflight/" + str(uuid.uuid4())
    payload = os.urandom(64)
    try:
        client.put_object(Bucket=bucket, Key=key, Body=payload, ContentType="application/octet-stream")
        response = client.get_object(Bucket=bucket, Key=key)
        body = response["Body"].read()
        if body != payload:
            raise RuntimeError("object storage canary read-back did not match")
        client.delete_object(Bucket=bucket, Key=key)
        return {"upload": True, "read_back": True, "delete": True}
    except Exception:
        try:
            client.delete_object(Bucket=bucket, Key=key)
        except Exception:
            pass
        raise


def run_preflight() -> dict:
    if not _postgres_url():
        raise RuntimeError("UAA_DATABASE_URL is not configured")
    if psycopg is None:
        raise RuntimeError("psycopg is not installed")
    with tempfile.TemporaryDirectory(prefix="uaa-preflight-") as scratch:
        artifacts = ArtifactStore(Path(scratch) / "scratch", ":memory:")
        JobStore(":memory:")
        RetentionScheduler(artifacts)
        with psycopg.connect(_postgres_url(), connect_timeout=5) as db:
            db.execute("SELECT 1").fetchone()
            required = {"artifacts", "artifact_scans", "jobs", "audit_events", "artifact_retention_lock"}
            present = {row[0] for row in db.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
            ).fetchall()}
            missing = sorted(required - present)
            if missing:
                raise RuntimeError("managed PostgreSQL schema is incomplete: " + ", ".join(missing))
        object_result = probe_object_storage(artifacts._s3, artifacts._bucket)
        return {
            "postgres": "connected",
            "schema": "ready",
            "object_storage": object_result,
            "bucket_name_configured": bool(artifacts._bucket),
            "credentials_printed": False,
            "production_release_approved": False,
            "note": "Connectivity only. Independently verify bucket public-access policy, provider-side encryption, least-privilege credentials, backups and restore.",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = run_preflight()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:400]}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, **result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
