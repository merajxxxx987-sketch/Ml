# Tool Execution Architecture

## Goal
The mobile app is a control plane. External tools run on a trusted, isolated backend worker. Do not bundle JADX, APKTool, ADB, Gradle, Android SDK, MobSF, Docker or arbitrary shell access into the Android APK.

## Required backend components
1. Authenticated API gateway validating user/session and workspace scope.
2. Job broker for typed tasks, timeouts, resource limits, cancellation and audit IDs.
3. Ephemeral non-root worker per job; no host mounts/Docker socket; restricted egress; CPU/RAM/disk/time quotas.
4. Tool manager with pinned, checksum/signature-verified tool versions.
5. Typed adapters with fixed allowlisted operations only.
6. Scoped artifact store with retention, secret redaction and safe output references.
7. Result analyzer returning bounded structured findings.

## Security boundaries
- Never execute arbitrary LLM-generated shell text. AI selects a typed operation; backend maps it to fixed argument arrays.
- Treat APKs/repositories as untrusted; scan in disposable sandboxes without credentials.
- Read-only inspection is default. Rebuild, modify, install, device control, deploy, delete, signing and external network require scoped owner approval.
- Never expose API/signing keys, personal profile files, environment files or worker credentials to agents/logs.
- Canonicalize paths; reject traversal/symlink escapes. Enforce authorization server-side.
- Record tool/version, input hash, actor, approval, lifecycle, exit code and output artifact IDs. Never log secret values.
- Apply quotas, timeouts, cancellation, output caps, malware scanning and retention.

## Worker foundation (repository source; not deployed)
- Non-root Python 3.12/FastAPI worker with authenticated probes and typed APK operations: `apk.inspect`, `apk.decompile` (JADX), `apk.decode_resources` (APKTool).
- Typed source scans: `source.semgrep`, `secrets.gitleaks`, `filesystem.trivy`.
- Specialist Dockerfiles for Android SDK/Gradle/ADB, JADX/APKTool and Semgrep/Gitleaks/Trivy; internal-only MobSF compose template.
- Android image now sets an explicit Java 17 runtime, validates SDK manager layout and SDK packages, verifies Google's command-line-tools SHA-256 and Gradle's official distribution checksum. CI Docker builds use plain progress output and explicit SDK root in smoke tests.
- Docker images are source definitions until a completed CI build/smoke test verifies them.

## Broker, artifacts and audit (libraries; not deployed)
- Job broker: typed job metadata, immutable input hashes, idempotency, bounded results and one-job worker leases.
- Artifact ingestion: private UUID storage, streaming SHA-256, size limits, APK manifest check and quarantine-first status.
- ZIP metadata inspection rejects unsafe paths, symlinks, encrypted/duplicate entries, excessive entry count/expanded size/compression ratio/path depth. No archive extraction occurs.
- One-use scan lease binds artifact ID, trusted scan-job ID, SHA-256, token and expiry. Approval consumes the lease; worker re-hashes before opening.
- Append-only audit log primitive stores allowlisted scoped events in a hash chain; SQLite triggers block ordinary update/delete and verification detects changed history. Not yet wired to every state transition or backed by external WORM storage.

## Gateway contract — not implemented
- Mobile never calls worker directly or receives worker/scanner bearer tokens.
- Gateway validates signed session (issuer, audience, expiry, signature) and workspace membership; never trusts client user IDs or role headers.
- Login remains paused. No unauthenticated temporary endpoint. Keep gateway disabled until identity and ACL are ready.
- Clients send operation enum and workspace-scoped artifact ID only—never paths, executable names, flags, URLs or shell commands.
- Worker lease is private, short-lived and one-job scoped. Cancellation must stop worker and revoke lease.
- Destructive/sensitive operations require explicit owner approval recorded server-side.

## Remaining production work
- Identity provider, signed-session validation, workspace ACLs, rate/concurrency quotas and authenticated gateway.
- Real isolated malware scanner adapter/callback and scanner attestation wiring.
- Artifact expiry/deletion scheduler, audit wiring for every state transition, off-host immutable audit storage, encrypted storage, backups/restore and monitoring.
- Disposable per-job runtime, egress denial, resource quotas, worker cancellation and output lifecycle.
- MobSF gateway integration, Maestro/emulator image, app job/result UI and device testing.
- No image is considered installed/deployed until CI and deployment verify it. Android Studio GUI is not part of headless workers; Android SDK CLI + Gradle are used.
