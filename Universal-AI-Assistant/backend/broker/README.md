# Internal job broker primitives

This package is a trusted-backend Python library only: **there are no HTTP routes, public endpoints, worker claim endpoints, or mobile connections here**.

## Job queue
- Typed APK/security-scan jobs use managed PostgreSQL when `UAA_DATABASE_URL` is configured; SQLite remains the local-development fallback. PostgreSQL claim/idempotency transitions are serialized with transaction-scoped advisory locks.
- Existing SQLite jobs are not copied automatically. Use the offline migration utility below during a maintenance window before switching a live installation.
- The job store does not provision a database or expose worker HTTP routes.
- Typed APK/security-scan jobs, idempotency scoped to actor + workspace, immutable input SHA-256 fingerprints and bounded results.
- Short-lived one-job worker leases with expiry/retry limits; only the matching worker lease can start/finish a job.
- Actor ownership checks for job lookup/cancellation. Gateway must separately enforce workspace membership.

## Private artifact ingestion and scanning
- Streams APK/ZIP uploads in 1 MiB chunks, computes SHA-256, enforces limits, and uses server UUID storage keys. SQLite/local mode stores files under a private `0700` directory with `0600` files; managed mode stores bytes in a configured private S3-compatible bucket and keeps only metadata/scan leases in PostgreSQL.
- When `UAA_DATABASE_URL` is set, the artifact store fails closed unless `UAA_OBJECT_STORAGE_BUCKET`, `UAA_OBJECT_STORAGE_ACCESS_KEY_ID` and `UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY` are present and both `psycopg` and `boto3` are installed. Optional settings: `UAA_OBJECT_STORAGE_ENDPOINT` and `UAA_OBJECT_STORAGE_REGION` (default `auto`). Keep the bucket private, enable provider-side encryption at rest, and scope the access key to this bucket only. The broker uses S3 upload/download/delete operations and temporary local scratch files only; it does not expose public object URLs.
- APKs must contain `AndroidManifest.xml`. ZIP metadata is checked without extraction for unsafe paths, symlinks and other special files, encrypted/duplicate entries, entry count, expanded size, compression ratio and path depth.
- Every upload starts quarantined. A one-use scan lease binds artifact ID, trusted scan-job ID, SHA-256, random token and expiry. Wrong job/token/digest or expired leases cannot approve.
- Worker reads require approval, reject expired artifacts even before the cleanup scheduler runs, and re-hash stored bytes after reading from local disk or private object storage. Expired artifacts cannot start or complete a scan. Original filenames are display metadata only.
- PostgreSQL metadata and S3-compatible object storage are selected together by `UAA_DATABASE_URL`; SQLite + local files remain the development fallback. Use the offline migration utility below to verify and copy existing SQLite metadata and local objects.
- Scanner lease methods are trusted-internal primitives, not client-facing APIs. `scanner_adapter.py` now obtains a one-use lease, opens only the exact quarantined bytes for that job, requires the trusted scanner to return a measured SHA-256 plus engine/version and a strict verdict, then consumes the lease. Invalid digest or scanner exceptions revoke the lease and append `artifact.scan_failed`; the artifact stays quarantined for safe retry. The backend implementation is injected at trusted service composition time, never supplied by an HTTP/mobile client.

## Retention maintenance runner
- The Compose maintenance profile includes a one-shot `retention-scheduler` container using the same managed PostgreSQL and private object-storage credentials as the broker. It has no worker token and does not join the specialist worker network.
- Invoke it from a trusted external scheduler or an operator-controlled maintenance window:
  ```sh
  docker compose -f compose.workers.yml --profile maintenance run --rm retention-scheduler
  ```
- The process takes the durable single-runner lease, renews it between bounded batches, emits a compact JSON summary, and exits. A lease collision is a safe no-op. Configure an external schedule, alert on non-zero exits, and review the deletion count; the Compose profile itself is not a cron service and does not schedule itself.
- Defaults: 30-day retention, 100 objects per batch, at most 10 batches per invocation, 15-minute lease. Tune only after storage and database capacity review.

## Append-only audit foundation
`audit_log.py` provides a backend-only hash-chained audit log:
- Uses the same `UAA_DATABASE_URL` PostgreSQL database when configured; SQLite remains the local-development fallback. PostgreSQL appends serialize the global hash chain with a transaction-scoped advisory lock.
- Existing SQLite events are not copied automatically. Preserve and verify/export the old chain before switching a live installation.
- SQLite uses triggers to reject ordinary UPDATE/DELETE. PostgreSQL relies on restricted database roles plus hash-chain verification; grant the runtime role only the required INSERT/SELECT privileges where possible.
- Allowlisted event types, trusted actor/workspace scope, bounded canonical JSON details.
- Hash-chained events with previous-event hash and per-event SHA-256.
- SQLite triggers reject ordinary UPDATE/DELETE; `verify_chain()` detects tampering.
- Workspace-scoped pagination and test coverage.
- Job and artifact lifecycle transitions append their audit events inside the same database transaction as the state change (SQLite locally, PostgreSQL in managed mode): job create/lease/start/success/failure/cancel/lease-expiry and artifact ingest/scan-start/approve/reject/owner-revoke/retention-expiry.
- This remains a backend library, not exported through an API. Events in each store are chained within its database. There is not yet a unified cross-database event stream. Production still needs off-host immutable backups/WORM storage and monitoring because a privileged database administrator can alter the database and triggers.

## Trust boundary
The future gateway must verify a real signed user session (issuer, audience, signature and expiry), derive actor/workspace IDs from trusted identity and enforce workspace membership. Actor equality checks are not a substitute for workspace ACL authorization. Worker/scanner tokens must travel only over a private authenticated channel and never reach mobile clients.

## Still required before production
- Identity provider/session validation, workspace ACL database and authenticated API gateway.
- Public upload/download service, scanner executable adapter/callback, worker launcher and mobile connection.
- Deploy and verify the managed PostgreSQL database and private S3-compatible bucket; run and review the dry-run migration, then apply separately for every legacy broker SQLite DB before switching runtime configuration. Configure least-privilege bucket credentials and provider-side encryption.
- External scheduling/monitoring of the one-shot retention runner, stronger secure-deletion guarantees, audit export/unification across databases, off-host immutable audit storage, encrypted volumes, backups and restore tests.
- Disposable per-job container/VM, deny-by-default egress, enforced CPU/RAM/disk/time quotas and operational monitoring.

Keep the app gateway disabled until identity and authorization are configured. Rebuild, edits, install, signing, device control, release, deployment, deletion and outbound network operations require separate server-side owner approval.


## Artifact lifecycle and retention
- New artifacts receive a configurable expiry timestamp (30 days by default); the database migration adds the expiry column to existing installations.
- Trusted owners can revoke an artifact within their actor + workspace scope. Revocation marks a durable `deleted` tombstone and removes any active scan lease before unlinking the private object.
- `retention_scheduler.py` wraps `purge_expired` in a database-backed single-runner lease, bounded batch count and explicit run summary. With managed mode it uses the same PostgreSQL database and transaction/advisory locking from the artifact store; local development uses SQLite. The lease expires for crash recovery, is renewed before each bounded batch, and is released on completion. The migration utility deliberately resets any inherited lease so a stale SQLite owner cannot block cleanup after cutover. Production still requires an external trusted scheduler/one-shot runner, monitoring and restore tests. An expired lease permits crash recovery; overlapping runs are rejected. It is a trusted-backend library, not a public endpoint or deployed cron job.
- Successfully unlinked objects receive a unique `deleted:<artifact_id>` storage-key sentinel (preserving the database UNIQUE constraint) while tombstone metadata remains. If unlink fails or the process crashes first, the key remains and the next run retries cleanup. Completed tombstones no longer occupy every future purge batch.
- On every worker open, local files are opened with `O_NOFOLLOW` where supported and checked as regular files; both local and object-storage bytes are re-hashed against the scanner-approved SHA-256 before return. This detects post-approval mutation; it is defense in depth, not a substitute for private bucket policies and a hardened host.
- Worker access is denied immediately after revocation. Tombstone metadata remains for audit correlation; this is not a promise of forensic/physical erasure on SSD, snapshots or backups.
- No scheduler deployment, API endpoint or user-facing deletion screen is enabled yet; deployment must schedule the method from trusted backend code and separately audit the action.


## Workspace identity and ACL primitives
- `workspace_acl.py` adds a server-side membership table and role checks for owner/admin/member. Workspace creation derives the first owner from a verified principal; grant/revoke operations enforce role hierarchy and protect workspace ownership.
- Admins can add/revoke ordinary members but cannot create/promote admins, grant ownership or revoke another admin. Owners may grant roles; ownership itself cannot be revoked through member removal.
- The module deliberately does **not** parse or verify bearer tokens. The future gateway must use an operator-configured OIDC/JWT verifier to validate signature, issuer, audience, expiry and revocation, then pass only its verified principal into this ACL. Never build a principal from client-supplied user IDs, roles or workspace headers.
- This is a tested backend primitive, not a deployed identity provider, login flow or HTTP gateway. No route is enabled by this change.

## MobSF static-analysis client (server-side only)
- `mobsf_client.py` implements MobSF's upload → scan → JSON-report workflow using the documented `/api/v1/upload`, `/api/v1/scan` and `/api/v1/report_json` endpoints.
- The client requires HTTPS with normal certificate/hostname verification and an exact operator-configured hostname allowlist. It does not follow redirects, does not log credentials or response bodies, and bounds upload and response sizes and request timeouts.
- APK multipart bodies are staged in a disk-backed temporary file and transmitted in chunks; APK bytes are SHA-256 measured and compared with the artifact lease digest before any network upload.
- `mobsf_backend.py` bridges reports to `ArtifactScannerAdapter`. A trusted server must inject an explicit verdict policy and pinned MobSF engine version. There is deliberately no default “security score means approved” assumption.
- Fake-transport tests cover endpoint order, authentication header, response attestation, HTTPS/host restrictions, upload bounds, digest binding and fail-closed report handling. No live MobSF endpoint or API key is configured in this repository.
- Compose currently exposes MobSF only on an internal Docker network and does not configure TLS. Before runtime connection, deploy an internal TLS endpoint/proxy with a certificate trusted by the broker, add the broker to the private scanner network, and supply the API key through a server-side secret manager. Do not weaken TLS verification or put the key in the app.
- The client intentionally does not blindly retry POST requests: an upload/scan request may have reached MobSF even if the response was lost. The broker adapter revokes the one-use artifact lease on failure so the job can be retried safely; operators should monitor and periodically clean orphaned MobSF scan records.

### Offline SQLite migration utility
- `migrate_sqlite_to_managed.py` is dry-run by default. It opens the source DB read-only, verifies its audit hash chain, rejects symlinked/over-permissioned roots and files, verifies every live artifact's size/SHA-256, and checks metadata conflicts before importing.
- It copies artifacts to the private bucket, migrates artifact metadata and jobs, merges verified audit events into the target chain, and preserves each source audit hash in `audit_event_migration_provenance`. It re-chains events in the target because separate SQLite stores may have independent genesis chains.
- Ephemeral scan leases are not copied; old leased/running jobs are reset to queued with worker credentials cleared. The retention lease is reset. The source DB and source files are never deleted or changed.
- Example dry-run: `python migrate_sqlite_to_managed.py --source-db /secure/path/artifacts.sqlite3 --source-root /secure/path/objects --source-name legacy-artifacts`. Review counts and hashes. Stop all writers/workers/schedulers, then repeat with `--apply`. Run once per distinct broker SQLite DB, using its matching private object directory and a unique `--source-name`. Do not switch runtime config until target counts, `verify_chain()`, object read-back, retention and restart tests pass.
- The utility does not migrate owner sessions, device-lock registrations, GitHub proposals, or unrelated gateway databases. Those remain a separate migration task.

### Managed artifact storage configuration
- `UAA_DATABASE_URL`: managed PostgreSQL connection string. Setting it selects PostgreSQL metadata and requires private object storage; it does not silently fall back to SQLite.
- `UAA_OBJECT_STORAGE_BUCKET`: private S3-compatible bucket name.
- `UAA_OBJECT_STORAGE_ACCESS_KEY_ID` and `UAA_OBJECT_STORAGE_SECRET_ACCESS_KEY`: server-side credentials; never commit them or expose them to mobile clients.
- `UAA_OBJECT_STORAGE_ENDPOINT`: optional provider S3 endpoint URL. `UAA_OBJECT_STORAGE_REGION`: optional region (defaults to `auto`).
- The bucket must have public access blocked and provider-side encryption enabled. Restrict the key to only the required bucket operations. Do not configure public-read ACLs or create public download URLs.
- No live database or object bucket is provisioned by this repository. Once credentials are configured in the server environment, run `python managed_storage_preflight.py` from this directory. It performs read-only PostgreSQL connectivity/schema checks and a random short-lived private-bucket put/get/delete canary without printing credentials. It does not verify public-access policy, encryption, backups or restore; check those independently before production.

### MobSF server configuration
The trusted backend composition factory is `mobsf_config.py`:
- `MOBSF_BASE_URL`: internal HTTPS URL, for example `https://mobsf.internal`.
- `MOBSF_API_KEY`: MobSF API key injected from the backend secret manager; never commit it or pass it to the app.
- `MOBSF_ALLOWED_HOSTS`: comma-separated exact DNS hostnames; wildcards and URL syntax are rejected.
- `MOBSF_ENGINE_VERSION`: operator-pinned MobSF image/build version recorded in scan attestations.
- Optional limits: `MOBSF_MAX_UPLOAD_BYTES` (default 256 MiB), `MOBSF_MAX_RESPONSE_BYTES` (default 8 MiB), `MOBSF_TIMEOUT_SECONDS` (default 30), and `MOBSF_SCAN_TIMEOUT_SECONDS` (default 300).
- Call `build_artifact_scanner(store, verdict_policy=...)` only from trusted backend startup code. The policy must be reviewed and explicitly supplied by the operator. Missing settings, non-HTTPS endpoints, wildcard hosts or invalid limits fail closed.
- The MobSF API scan request includes the returned scan hash, APK scan type, sanitized file name and `re_scan=0`; the JSON report is fetched only after the scan request succeeds.
- CI run `44992874796` broker-tests passed **86/86 tests** on the PR merge ref, including all MobSF client/config/backend regression tests. This is fake-transport and local-store integration coverage, not a live MobSF service scan.


## Gateway-triggered APK scan endpoint
- The owner-only gateway route `POST /v1/admin/artifacts/{artifact_id}/scan` runs the existing `ArtifactScannerAdapter` against the configured internal MobSF TLS endpoint.
- The gateway requires `MOBSF_VERDICT_POLICY=trusted_python_module:function_name`. The referenced module must be installed in the gateway Python environment and callable with the MobSF JSON report, returning exactly `approved` or `rejected`. This is operator-owned policy code, not a client-provided expression. No default policy is supplied and the gateway never maps a MobSF score to approval automatically.
- Missing policy, MobSF credentials, HTTPS endpoint, host allowlist or engine version fails closed. A failed scan aborts its one-use scan lease and leaves the artifact quarantined; only a matching digest + valid scanner identity + explicit policy verdict can change artifact status.
- The endpoint currently scans APKs only. Source archive security analysis and automated queue dispatch still require a separate trusted orchestration path. No live MobSF service is provisioned by this repository.


## Durable worker consumer (new, not yet deployed)
- `worker_consumer.py` claims one durable broker lease, marks the job running, opens only an approved artifact for the exact owner/workspace, verifies the job digest against the artifact attestation, and stages bytes into a UUID-scoped private worker workspace.
- The first executable consumer path is intentionally limited to approved APK operations. Source-archive jobs fail closed until a trusted source-scanner verdict and safe archive extraction path are implemented; no ZIP is extracted by this consumer.
- The consumer dispatches only the typed operation and relative input path over the configured private worker HTTPS endpoint. It never forwards shell strings or user-supplied paths.
- While the worker runs, the consumer renews the broker lease and checks the durable job status. An owner cancellation is relayed to the worker's private cancellation endpoint; a cancelled broker job is not overwritten by a late worker result.
- Worker results are bounded by the worker response limit and JobStore's bounded JSON result limit. The consumer stores structured result fields, not raw process logs.
- Required runtime settings: `UAA_JOB_DB_PATH`, `UAA_ARTIFACT_ROOT`, `UAA_ARTIFACT_DB_PATH`, `UAA_WORKER_URL`, `UAA_WORKER_TOKEN`, and `UAA_WORKER_WORKSPACE_ROOT`. Add `UAA_REVERSE_WORKER_URL/TOKEN` for JADX/APKTool and `UAA_SOURCE_WORKER_URL/TOKEN` for Semgrep/Gitleaks/Trivy. The consumer process and worker service must share the same private workspace volume; the consumer must also have access to the same broker DB and artifact storage. Keep the worker endpoint private and never publish its token to the app.
- Start only after the private worker, shared volumes and trusted DB/storage are provisioned: `python worker_consumer.py` from this directory. This is a runnable process entry point, not a deployed service. No live job has been executed.
- Regression tests cover private endpoint validation, symlink-root rejection, verified APK staging, completion result persistence and source-archive fail-closed behavior. CI/runtime execution is still required before this consumer is considered verified.


### Consumer image and deployment boundary
- `consumer.Dockerfile` packages the durable consumer as an unprivileged UID 10002 process. Build from `backend/broker` with `docker build -f consumer.Dockerfile -t uaa-broker-consumer .`.
- Mount the exact same private broker database/artifact storage and worker workspace into the consumer and its worker. For local SQLite mode, the consumer must see the same `UAA_JOB_DB_PATH` and `UAA_ARTIFACT_DB_PATH` files as the gateway; for managed mode, both services must use the same PostgreSQL database and private object bucket. The worker must mount the consumer's `UAA_WORKER_WORKSPACE_ROOT` at its configured `WORKSPACE_ROOT`.
- `UAA_WORKER_URL`, `UAA_REVERSE_WORKER_URL`, and `UAA_SOURCE_WORKER_URL` must point to their respective private HTTPS worker endpoints with a certificate trusted by the consumer. The worker container's plain HTTP port must not be exposed publicly; place an internal TLS proxy/service mesh in front of it. The consumer refuses non-local HTTP URLs and redirects.
- The image is not a deployment. No Compose service, TLS proxy, shared volume, secret injection, private network or host is configured by this commit. Do not start it until those boundaries are in place. Container-level hardening and disposable per-job isolation remain separate release gates.


## Source archive scanning and execution
- The owner-only gateway scan route now accepts quarantined `source_archive` artifacts as well as APKs. Source ZIPs are opened only through the one-use scanner lease and their exact SHA-256 is rechecked.
- `source_archive_scanner.py` safely extracts into a UUID-scoped workspace shared with the private worker. It rejects traversal, absolute/drive paths, empty/dot/dot-dot components, symlinks/special files, encrypted entries, duplicate paths, excessive depth, entry count, expanded size and compression ratios. It never calls `extractall`.
- It runs three typed operations in order: Semgrep, redacted Gitleaks, and Trivy. All three must return a bounded, valid `completed` result before the trusted policy is called. The policy receives scanner summaries only (no raw secret values) and must return exactly `approved` or `rejected`. Missing policy, unavailable scanner, malformed report, digest mismatch or worker failure leaves the artifact quarantined.
- Configure `SOURCE_VERDICT_POLICY=trusted_module:function` on the gateway. The function must be operator-installed/mounted code. There is intentionally no default score threshold or built-in auto-approval policy.
- Gateway, consumer and worker must mount the same private `UAA_WORKER_WORKSPACE_ROOT` / `WORKSPACE_ROOT` volume. The worker endpoint must be HTTPS with a trusted certificate, reachable only on a private network, and its bearer token must remain server-side.
- Approved source archive jobs are now staged by the durable consumer using the same safe extractor and re-hashed against the approved artifact/job digest before a typed scan is dispatched. The consumer never extracts untrusted archives before approval.
- Trivy is configured with `--offline-scan`. Its vulnerability database must be securely preloaded/mounted by the operator; if the DB is missing or stale enough to block scanning, the job fails closed rather than downloading from the worker at scan time.
- Tests cover clean/rejected policy decisions, traversal and symlink rejection, digest mismatch, all three scanner calls, source archive staging and owner-only history APIs. They are committed but must be run by CI before this integration is verified.


### Specialist worker routing
- `apk.inspect` uses `UAA_WORKER_URL` / `UAA_WORKER_TOKEN` (general worker).
- `apk.decompile` and `apk.decode_resources` use `UAA_REVERSE_WORKER_URL` / `UAA_REVERSE_WORKER_TOKEN` (ReverseEngineering image).
- `source.semgrep`, `secrets.gitleaks`, and `filesystem.trivy` use `UAA_SOURCE_WORKER_URL` / `UAA_SOURCE_WORKER_TOKEN` (SecurityScan image).
- Gateway source-archive quarantine scanning uses the same dedicated source scanner endpoint and a trusted `SOURCE_VERDICT_POLICY`.
- Missing specialist endpoints fail closed; there is no fallback to an image that may not contain the required tool. All three services must mount the same private `/workspaces` volume for broker staging and scanner pre-approval.


### Consumer runtime hardening (operator deployment gate)
The consumer image runs as UID 10002, but image defaults alone are not a sandbox. A local operator deployment should use a read-only root filesystem, drop every Linux capability, disallow privilege escalation, bound PIDs/memory/CPU, and mount only the required private writable volumes. Example flags (adapt paths and limits to the host):
```sh
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=64 --memory=512m --cpus=0.5 \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  -v /private/uaa-data:/data:rw \
  -v /private/uaa-workspaces:/workspaces:rw \
  --env-file /private/uaa-consumer.env \
  uaa-broker-consumer:dev
```
The gateway, general worker, reverse-engineering worker and security scanner should each run as separate services on private networks with distinct tokens and least-privilege volumes. Do not publish worker ports. Use an operator-managed HTTPS service endpoint and trusted CA for each specialist. Per-job disposable container isolation, outbound network policy, disk quotas, and production orchestration remain release gates; this consumer process is not a substitute for them.


## Private broker + specialist worker deployment template
`compose.workers.yml` is a private-network deployment template for the durable consumer and three separate specialist APIs (APK inspection, JADX/APKTool, and Semgrep/Gitleaks/Trivy). It publishes no host ports. The broker and workers share only the per-job workspace volume; the consumer uses managed PostgreSQL plus a private S3-compatible object bucket for durable queue/artifact state. The gateway must use the same PostgreSQL/object-storage configuration and attach to both `uaa-worker-private` and `uaa-broker-egress`; it also needs its normal provider-egress network for configured AI APIs. For source-archive scanning, mount the named volume `uaa-worker-workspaces` at `/workspaces`, set `UAA_WORKER_WORKSPACE_ROOT=/workspaces`, join supplementary group `10001`, set `UAA_SOURCE_WORKER_URL=https://source-worker:8080` and its matching source token, and trust the internal CA through `SSL_CERT_FILE`. The gateway and worker must see the exact same mounted workspace path; otherwise source scanning cannot run. The broker consumer also joins `uaa-broker-egress` to reach the managed database and private object-storage endpoint; specialist workers have no egress network.

Before starting:
- Provision PostgreSQL and a private S3-compatible bucket with encryption and a least-privilege access key. Supply `UAA_DATABASE_URL`, bucket, key, secret and endpoint only through the deployment secret manager/environment. Never put them in this repository or an app build.
- Create the external Docker volume named by `UAA_TRIVY_CACHE_VOLUME` (default `uaa-trivy-cache`) and preload a verified, current Trivy vulnerability database and metadata using a separate controlled update process. The scanner mounts this volume read-only and runs offline. An empty or stale cache must cause scans to fail closed.
- Provision an internal CA, a TLS certificate whose SAN covers `general-worker`, `reverse-worker`, and `source-worker`, and its private key. Supply `WORKER_CA_FILE`, `WORKER_TLS_CERT_FILE`, and `WORKER_TLS_KEY_FILE` as host paths. The broker validates TLS using the mounted CA; do not disable certificate verification.
- Supply three independent random worker bearer tokens (`UAA_WORKER_TOKEN`, `UAA_REVERSE_WORKER_TOKEN`, `UAA_SOURCE_WORKER_TOKEN`) through a secret manager. The matching worker receives only its own token.
- Ensure the gateway, broker and worker stack share the same private database/object storage configuration. The gateway needs its own external/provider egress network; the worker network is intentionally `internal: true`.
- Review host capacity before starting: default limits reserve up to 12 GiB memory and 8.5 CPU across workers and broker. Adjust limits only after threat and capacity review. Docker Compose limits are host-level guardrails, not disposable per-job VM isolation or a substitute for kernel/cgroup policy.
- Build and validate with `docker compose -f compose.workers.yml config --quiet` and `docker compose -f compose.workers.yml build`. Start only after all secret, TLS, storage, Trivy-cache, backup and monitoring prerequisites are met.

This template is not a live deployment. No database, bucket, TLS key, worker token, Trivy database or running service is included in source control. A healthy TCP healthcheck confirms only that a worker port accepts connections; the first authenticated TLS probe and owner-approved end-to-end job must still be performed after deployment.


Workspace access note: the compose template initializes the shared worker workspace volume from the worker image with setgid group `10001`. The broker consumer joins that supplementary group and creates each job directory as mode `2770`; worker output directories are also group-writable. This is required because the broker runs as UID `10002` while specialist workers run as UID/GID `10001`. Do not remove the group permissions or mount the workspace with incompatible ownership; the broker must be able to clean completed/failed job output without granting world access.
