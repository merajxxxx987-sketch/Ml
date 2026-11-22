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
- One-use scan lease binds artifact ID, trusted scan-job ID, SHA-256, token and expiry. The trusted scanner adapter opens only those quarantined bytes, validates the scanner's measured digest/engine/version and consumes the lease on verdict. Failed scans invalidate the lease and remain quarantined. Worker re-hashes approved bytes before opening.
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
- Deploy a real isolated malware-scanner backend (the trusted adapter contract and exact-byte attestation are now implemented; production scanner service/network isolation still required).
- Artifact expiry/deletion scheduler, audit wiring for every state transition, off-host immutable audit storage, encrypted storage, backups/restore and monitoring.
- Disposable per-job runtime, egress denial, resource quotas, worker cancellation and output lifecycle.
- MobSF gateway integration, Maestro/emulator image, app job/result UI and device testing.
- No image is considered installed/deployed until CI and deployment verify it. Android Studio GUI is not part of headless workers; Android SDK CLI + Gradle are used.


## Coordinated delivery: two parallel workstreams

This project is intentionally delivered as two coordinated tracks, not as a tools-only project:

### Track A — AI assistant and mobile app
- Preserve the nine-agent model: Mira/Scout/Echo/Verity and Atlas/Pixel/Forge/Sentinel/Skeptic.
- Keep Atlas as engineering lead and Admin/ as priority routing only; neither is an authentication or permission bypass.
- Continue the mobile experience (Home, Team, Tasks, Admin, Tools), persistent task history, real conversation/provider adapters, server-backed task state and user-facing job progress.
- Keep the app honest about tool/agent readiness: a catalog item is not an installed tool, a queued task is not a running task, and an injected runner is not a live AI provider.
- Do not migrate private legacy profile files, credentials or signing material into the app repository.

### Track B — developer and reverse-engineering tools
- Build and verify the Android SDK/Gradle/ADB, JADX/APKTool and Semgrep/Gitleaks/Trivy worker images; deploy MobSF only as a separately isolated service.
- Complete the broker, quarantine scanner attestation, artifact retention/deletion, audit wiring and disposable per-job sandbox.
- Keep tool operations typed and bounded; never expose arbitrary shell, paths, flags or worker credentials to the mobile client.

### Shared integration boundary
- Added packages/agent-core/src/tool-execution.ts as the first shared capability contract. It maps approved typed broker operations to the agents allowed to request them and validates artifact SHA-256, workspace identity, operation risk and approval state before a client-side request can be planned.
- Added packages/agent-core/tests/tool-execution.test.mjs for allowlist, digest, agent capability and risk-escalation checks.
- This is a client-side planning guard only. The trusted gateway must independently authenticate the user, authorize workspace/artifact access, verify the stored digest and enforce server-side owner approval. It does not call the worker or execute tools yet.
- Work in both tracks should proceed in parallel against this shared contract, with integration tests added whenever either side changes the contract.

### Delivery gates
1. Fix and verify the existing Android SDK image failure from its exact Actions log; then run all specialist image smoke tests.
2. Complete retention/deletion and audit event wiring; add a real scanner adapter that attests the exact quarantined bytes.
3. Complete signed-session identity and workspace ACL before enabling any gateway route.
4. Connect gateway → broker → disposable worker → artifact result; never expose worker tokens to the app.
5. Connect agent capability selection and mobile task/result UI to the authenticated gateway.
6. Run both workstreams' unit tests, integration tests, Docker builds, Android bundle/typecheck, APK build and physical-device checks.
7. Keep the PR draft and main branch untouched until the user explicitly approves release/merge.


## Artifact retention and deletion
- Artifact ingestion now assigns a configurable expiry timestamp (default 30 days), with an additive SQLite migration for existing artifact databases.
- Owner deletion is actor/workspace scoped, revokes worker access immediately, invalidates outstanding scan leases, and retains a metadata tombstone. Filesystem unlink is retried by the bounded expiry cleanup routine if an earlier cleanup was interrupted.
- `purge_expired` is a trusted-backend primitive only. A production scheduler, audit integration and operational alerting are still required. Filesystem unlink does not guarantee erasure from SSD wear-leveling, snapshots or backups; use encrypted volume/key lifecycle and backup expiry for stronger erasure guarantees.


## Provider execution contract — source only, not live
- Added `packages/agent-core/src/provider-contract.ts`: typed provider IDs (Gemini, Qwen, Groq, OpenRouter), bounded conversation/task validation, normalized result/usage types and transient-only fallback policy.
- The client contract contains no API credentials, bearer tokens, provider URLs or arbitrary headers. Trusted backend adapters must load credentials from server-side secret storage and derive actor/workspace identity from a verified signed session.
- Authentication, policy, invalid-request failures never silently fall back to another provider; only rate-limit, unavailable and timeout failures may advance through configured providers.
- This is a shared type/validation boundary and test coverage, not a live provider adapter, gateway, credential store or AI execution. The mobile task queue remains local until server-side identity and gateway are implemented.


### Latest image-build fixes (2026-11-22; awaiting CI)
- AndroidBuild PATH now includes `/usr/sbin:/sbin`, because the image's custom Android PATH had hidden the installed `useradd` binary.
- Base and security-scanner slim images explicitly install Debian `passwd` for non-root worker creation.
- Trivy archive is downloaded under the exact checksum-manifest filename before `sha256sum --check`, avoiding a false missing-file failure.
