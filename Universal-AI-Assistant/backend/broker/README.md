# Internal job broker primitives

This package is the durable queue/state foundation for the future API gateway. It is a Python library only: **there are no HTTP routes, public endpoints, worker claim endpoints, or mobile connections here**.

## What it provides

- SQLite-backed job records with an allowlist of typed APK and security-scan operations.
- Idempotent job creation scoped to actor + workspace.
- Artifact IDs and immutable SHA-256 input fingerprints; no client filesystem paths, shell strings, executable names or flags.
- Short-lived, one-job worker leases. Only the worker holding the matching lease token can start or finish that job.
- Lease expiry and bounded retry attempts.
- Result-size limits and actor ownership checks for job lookup/cancellation.
- Cancellation revokes the active lease so a late worker cannot publish a result.

## Trust boundary

The future gateway must verify a real signed user session (issuer, audience, signature and expiry), derive actor/workspace IDs from trusted identity and enforce workspace membership before calling this library. This module's actor equality check is defense in depth, not a substitute for workspace ACL authorization.

Worker identity and lease tokens must be delivered only over a private authenticated channel. Store the database on private persistent storage with restricted permissions and backups. Never expose this SQLite database or the worker token to the mobile app.

## Deliberately not included yet

- No unauthenticated development endpoint.
- No user login or identity provider.
- No workspace ACL database.
- No artifact upload/download service or malware scanning.
- No worker launcher, disposable container runtime, network policy or resource quotas.
- No event stream, remote cancellation signal or mobile UI integration.

The app gateway must remain disabled until the identity provider and server-side authorization are configured. Read-only operations are currently allowlisted; rebuild, edits, install, signing, device control, release, deployment, deletion and outbound network operations are not in this broker allowlist and will require a separate owner-approval design.
