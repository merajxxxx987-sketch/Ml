# Internal job broker primitives

This package is a trusted-backend Python library only: **there are no HTTP routes, public endpoints, worker claim endpoints, or mobile connections here**.

## Job queue

- SQLite-backed job records with an allowlist of typed APK and security-scan operations.
- Idempotent job creation scoped to actor + workspace.
- Artifact IDs and immutable SHA-256 input fingerprints; no client filesystem paths, shell strings, executable names or flags.
- Short-lived, one-job worker leases. Only the worker holding the matching lease token can start or finish that job.
- Lease expiry and bounded retry attempts.
- Result-size limits and actor ownership checks for job lookup/cancellation.
- Cancellation revokes the active lease so a late worker cannot publish a result.

## Private artifact ingestion and scanning

`artifact_store.py` adds backend-only upload storage for APK and ZIP source archives.

- Streams data in 1 MiB chunks; computes SHA-256 while enforcing upload limits.
- Uses server-generated UUID storage keys, restrictive file permissions, atomic temporary-file replacement, and actor/workspace-scoped metadata.
- APKs must contain `AndroidManifest.xml`. Archives are inspected without extraction and rejected for unsafe paths, symlinks, encrypted entries, duplicate paths, excessive entry count, excessive expanded size, excessive compression ratio, or excessive path depth.
- Every upload starts in `quarantined` state. No worker can read it until a trusted scanner completes a one-use scan lease.
- A scan lease binds the exact artifact ID, trusted scan-job ID, original SHA-256, random secret token and expiry. The completion callback must present all of them and the scanned digest must match both the lease and current artifact metadata.
- Only one active scan lease is allowed per artifact. Approval/rejection consumes the lease. Re-scanning approved or rejected artifacts is blocked.
- Worker reads re-hash the stored bytes before returning a file handle, detecting changes made after approval.
- Original filenames are display metadata only; archives are never extracted by ingestion.

The scanner lease methods are trusted-internal methods, not client-facing APIs. The future scanner adapter must obtain the lease from the trusted backend, pass only the exact artifact bytes to an isolated scanner, and return the measured digest with the result. Do not let a mobile client or worker request directly approve an artifact.

## Trust boundary

The future gateway must verify a real signed user session (issuer, audience, signature and expiry), derive actor/workspace IDs from trusted identity and enforce workspace membership before calling this library. Actor equality checks are defense in depth, not a substitute for workspace ACL authorization.

Worker identity and lease tokens must be delivered only over a private authenticated channel. Store databases and objects on private persistent storage with restricted permissions, encryption at rest, backups and tested restore procedures. Never expose database files or worker/scanner tokens to the mobile app.

## Still required before production

- No user login or identity provider, workspace ACL database, or authenticated API gateway.
- No public upload/download service, scanner executable adapter/callback endpoint, worker launcher or mobile connection.
- No production retention/deletion scheduler, immutable audit event store, encrypted volume, backup/restore automation or operational monitoring.
- No per-job disposable container/VM runtime, deny-by-default egress policy, or enforced CPU/RAM/disk quotas.

The app gateway must remain disabled until identity and authorization are configured. Read-only operations are currently allowlisted; rebuild, edits, install, signing, device control, release, deployment, deletion and outbound network operations require a separate owner-approval design.
