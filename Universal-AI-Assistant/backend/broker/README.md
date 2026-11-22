# Internal job broker primitives

This package is a trusted-backend Python library only: **there are no HTTP routes, public endpoints, worker claim endpoints, or mobile connections here**.

## Job queue
- SQLite-backed typed APK/security-scan jobs, idempotency scoped to actor + workspace, immutable input SHA-256 fingerprints and bounded results.
- Short-lived one-job worker leases with expiry/retry limits; only the matching worker lease can start/finish a job.
- Actor ownership checks for job lookup/cancellation. Gateway must separately enforce workspace membership.

## Private artifact ingestion and scanning
- Streams APK/ZIP uploads in 1 MiB chunks, computes SHA-256, enforces limits, uses server UUID storage keys and restrictive file permissions.
- APKs must contain `AndroidManifest.xml`. ZIP metadata is checked without extraction for unsafe paths, symlinks and other special files, encrypted/duplicate entries, entry count, expanded size, compression ratio and path depth.
- Every upload starts quarantined. A one-use scan lease binds artifact ID, trusted scan-job ID, SHA-256, random token and expiry. Wrong job/token/digest or expired leases cannot approve.
- Worker reads require approval, reject expired artifacts even before the cleanup scheduler runs, and re-hash stored bytes before opening. Expired artifacts cannot start or complete a scan. Original filenames are display metadata only.
- Scanner lease methods are trusted-internal primitives, not client-facing APIs. `scanner_adapter.py` now obtains a one-use lease, opens only the exact quarantined bytes for that job, requires the trusted scanner to return a measured SHA-256 plus engine/version and a strict verdict, then consumes the lease. Invalid digest or scanner exceptions revoke the lease and append `artifact.scan_failed`; the artifact stays quarantined for safe retry. The backend implementation is injected at trusted service composition time, never supplied by an HTTP/mobile client.

## Append-only audit foundation
`audit_log.py` provides a backend-only SQLite audit log:
- Allowlisted event types, trusted actor/workspace scope, bounded canonical JSON details.
- Hash-chained events with previous-event hash and per-event SHA-256.
- SQLite triggers reject ordinary UPDATE/DELETE; `verify_chain()` detects tampering.
- Workspace-scoped pagination and test coverage.
- Job and artifact lifecycle transitions now append their audit events inside the same SQLite transaction as the state change: job create/lease/start/success/failure/cancel/lease-expiry and artifact ingest/scan-start/approve/reject/owner-revoke/retention-expiry.
- This remains a backend library, not exported through an API. Events in each store are chained within that store's database; there is not yet a unified cross-database event stream. Production still needs off-host immutable backups/WORM storage and monitoring because a privileged database administrator can alter the database and triggers.

## Trust boundary
The future gateway must verify a real signed user session (issuer, audience, signature and expiry), derive actor/workspace IDs from trusted identity and enforce workspace membership. Actor equality checks are not a substitute for workspace ACL authorization. Worker/scanner tokens must travel only over a private authenticated channel and never reach mobile clients.

## Still required before production
- Identity provider/session validation, workspace ACL database and authenticated API gateway.
- Public upload/download service, scanner executable adapter/callback, worker launcher and mobile connection.
- Deployment/monitoring of the trusted retention scheduler, stronger secure-deletion guarantees, audit export/unification across databases, off-host immutable audit storage, encrypted volumes, backups and restore tests.
- Disposable per-job container/VM, deny-by-default egress, enforced CPU/RAM/disk/time quotas and operational monitoring.

Keep the app gateway disabled until identity and authorization are configured. Rebuild, edits, install, signing, device control, release, deployment, deletion and outbound network operations require separate server-side owner approval.


## Artifact lifecycle and retention
- New artifacts receive a configurable expiry timestamp (30 days by default); the database migration adds the expiry column to existing installations.
- Trusted owners can revoke an artifact within their actor + workspace scope. Revocation marks a durable `deleted` tombstone and removes any active scan lease before unlinking the private object.
- `retention_scheduler.py` wraps `purge_expired` in a SQLite single-runner lease, bounded batch count and explicit run summary. An expired lease permits crash recovery; overlapping runs are rejected. It is a trusted-backend library, not a public endpoint or deployed cron job.
- Successfully unlinked objects receive a unique `deleted:<artifact_id>` storage-key sentinel (preserving the database UNIQUE constraint) while tombstone metadata remains. If unlink fails or the process crashes first, the key remains and the next run retries cleanup. Completed tombstones no longer occupy every future purge batch.
- On every worker open, the stored file is opened with `O_NOFOLLOW` where supported, checked as a regular file, and re-hashed against the scanner-approved SHA-256 before bytes are returned. This detects post-approval mutation and blocks symlink replacement; it is defense in depth, not a substitute for private volume permissions and a hardened host.
- Worker access is denied immediately after revocation. Tombstone metadata remains for audit correlation; this is not a promise of forensic/physical erasure on SSD, snapshots or backups.
- No scheduler deployment, API endpoint or user-facing deletion screen is enabled yet; deployment must schedule the method from trusted backend code and separately audit the action.


## Workspace identity and ACL primitives
- `workspace_acl.py` adds a server-side membership table and role checks for owner/admin/member. Workspace creation derives the first owner from a verified principal; grant/revoke operations enforce role hierarchy and protect workspace ownership.
- Admins can add/revoke ordinary members but cannot create/promote admins, grant ownership or revoke another admin. Owners may grant roles; ownership itself cannot be revoked through member removal.
- The module deliberately does **not** parse or verify bearer tokens. The future gateway must use an operator-configured OIDC/JWT verifier to validate signature, issuer, audience, expiry and revocation, then pass only its verified principal into this ACL. Never build a principal from client-supplied user IDs, roles or workspace headers.
- This is a tested backend primitive, not a deployed identity provider, login flow or HTTP gateway. No route is enabled by this change.
