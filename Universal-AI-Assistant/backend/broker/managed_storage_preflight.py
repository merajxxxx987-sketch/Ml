"""Readiness probe for managed PostgreSQL + private S3-compatible artifact storage.

Uses a random, short-lived canary object and never prints connection credentials.
"""
from __future__ import annotations

import argparse
import json
import os
import uuid

try:
    import boto3
    from botocore.config import Config as BotoConfig
    import psycopg
except ImportError:
    boto3 = None
    BotoConfig = None
    psycopg = None

try:
    from .audit_log import _postgres_url
except ImportError:
    from audit_log import _postgres_url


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
    if boto3 is None or BotoConfig is None:
        raise RuntimeError("boto3 is not installed")
    required_env = ("UAA_OBJECT_STORAGE_BUCKET", "UAA_OBJECT_STORAGE_ACCESS_KEY_ID",
                    "UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY")
    missing_env = [name for name in required_env if not os.environ.get(name, "").strip()]
    if missing_env:
        raise RuntimeError("managed object storage configuration is incomplete")
    endpoint = os.environ.get("UAA_OBJECT_STORAGE_ENDPOINT", "").strip() or None
    if endpoint:
        from urllib.parse import urlsplit
        parsed = urlsplit(endpoint)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise RuntimeError("managed object storage endpoint must be a clean HTTPS URL")
    bucket = os.environ["UAA_OBJECT_STORAGE_BUCKET"].strip()
    client = boto3.client(
        "s3", endpoint_url=endpoint,
        aws_access_key_id=os.environ["UAA_OBJECT_STORAGE_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("UAA_OBJECT_STORAGE_REGION", "auto"),
        config=BotoConfig(connect_timeout=5, read_timeout=30,
                          retries={"max_attempts": 2, "mode": "standard"}),
    )
    with psycopg.connect(_postgres_url(), connect_timeout=5) as db:
        db.execute("SELECT 1").fetchone()
        required = {"artifacts", "artifact_scans", "jobs", "audit_events",
                    "artifact_retention_lock", "uaa_owner_sessions",
                    "device_lock_devices", "github_change_proposals"}
        present = {row[0] for row in db.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
        ).fetchall()}
        missing = sorted(required - present)
        if missing:
            raise RuntimeError("managed PostgreSQL schema is incomplete: " + ", ".join(missing))
    object_result = probe_object_storage(client, bucket)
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
