# Resume Checkpoint — 2026-11-22

## Latest progress — developer toolkit scope resumed
The user explicitly asked to continue by preparing the app so its AI can use development and reverse-engineering tools. Work below is committed on this same feature branch; main remains unchanged.

## Repository
- Repository: https://github.com/merajxxxx987-sketch/Ml
- Working branch: `work/universal-ai-assistant-foundation`
- Main branch has not been merged or changed by this work.
- Draft PR: https://github.com/merajxxxx987-sketch/Ml/pull/1

## Last verified foundation
- Agent-core CI: 26/26 tests passed.
- Mobile TypeScript typecheck passed.
- Android JavaScript bundle export passed.
- Legacy Python runtime offline tests: 22/22 passed locally.
- A GitHub Actions Android debug APK build was started; check the Actions run before assuming it completed:
  https://github.com/merajxxxx987-sketch/Ml/actions/runs/44928175772

## Implemented / committed
- Expo/React Native starter UI: Home, Team, Tasks, Admin.
- Nine-agent registry and preserved legacy command-name registry.
- `Admin/` urgent-priority parser and Atlas-first routing. This is not authentication or authorization.
- Local AsyncStorage task queue; queued tasks are not live AI executions.
- Dependency-aware orchestration with plan validation, dependency ordering, cycle rejection, failure propagation and cancellation handling.
- Shared owner-approval and repository-path policy helpers.
- Security model and development/release checklist.
- GitHub Actions workflow for agent-core tests and mobile typecheck.
- README and roadmap updated with verified vs pending scope.

## Not yet implemented / not verified
- Trusted backend authentication, owner verification and server-side approval records.
- Live provider integration (Gemini, Qwen, Groq, OpenRouter), real agent execution and real independent AI reviews.
- Search/research integrations, remote-agent CRUD/invites, widget sessions, file uploads and persistent server-side chat/memory.
- Full migration of the legacy Python runtime into the new project.
- Android APK build completion, installation and physical-device testing.
- GitHub Actions result for the latest debug APK run must be checked.

## Important safety / privacy notes
- Do not copy legacy `UNIVERSAL_AGENT/USER_PROFILE.md` into the new project or commit any personal profile, credentials, API keys, signing keys or user uploads.
- The original root ZIP remains in the public repository and may contain the legacy personal profile file. Do not delete or replace it without the user's explicit approval; recommend making the repository private or sanitizing a copy.
- Review legacy file tools before enabling them; enforce workspace boundaries, symlink-safe canonicalization, and server-side authorization.
- `Admin/` must never bypass authentication or owner approval.
- Keep MovieBox-inspired UI limited to free-tier patterns; no VIP/paywall screens.

## Next safe sequence when user resumes
1. Ask/listen to the user's new points before coding.
2. Recheck branch, latest commit, Draft PR and Actions results.
3. Inspect and safely migrate legacy runtime files without personal profile data.
4. Run all regression tests and update CI.
5. Build secure backend and real provider/agent execution only after explicit architecture review.
6. Do not merge to main or publish APK until user approves and release checks pass.

## Developer / reverse-engineering toolkit additions (2026-11-22)
- Added `packages/agent-core/src/toolkit.ts`: curated metadata catalog for JADX, APKTool, Android SDK, Gradle, ADB/Logcat, MobSF, Semgrep, Gitleaks, Trivy, Git, Python, Node.js, JDK and Maestro; typed availability result contract.
- Added `packages/agent-core/tests/toolkit.test.mjs`.
- Added `docs/TOOL_EXECUTION_ARCHITECTURE.md`: isolated worker design, install plan, typed operations, approval and security boundaries.
- Added a Developer Tool Library screen to the mobile app. It explicitly displays tools as NOT CONNECTED until a real backend probe exists.
- Updated README and roadmap.
- These additions are catalog/UI/docs only. No backend worker, real installation management, real tool execution, tool probing or APK upload pipeline exists yet.
- Next: provision an isolated Linux worker; install pinned tools; implement authenticated typed tool-job API and live availability probes; connect app UI to backend; run CI and verify APK build.


## Backend tool-worker foundation — 2026-11-22
- Added `backend/worker/app.py`: internal FastAPI service with bearer-token protection, executable probes and typed `apk.inspect` operation.
- Added `backend/worker/Dockerfile`: Python 3.12, Git, Node.js/npm, JDK 17, ADB and ZIP tools; runs as UID 10001.
- Added `backend/worker/requirements.txt`, operator/security README and unit tests.
- Hardened UUID workspace path validation; rejects traversal and symlink inputs; APK SHA-256 uses streaming reads.
- Added root `.github/workflows/tool-worker.yml` to run unit tests and build the Docker image on relevant PR/push changes.
- Commits are on `work/universal-ai-assistant-foundation`; main remains untouched.
- Not deployed or connected to mobile. The first image does NOT yet include JADX, APKTool, Android SDK command-line tools, Gradle, MobSF, Semgrep, Gitleaks, Trivy or Maestro. No user-facing upload/gateway/job broker exists.
- Next: verify new CI run; add checksum-pinned specialist tool images (MobSF separately), then authenticated gateway + job broker + ephemeral sandbox and only then connect the mobile app without exposing worker tokens.


## Specialist tool images and typed APK operations — 2026-11-22
- Added AndroidBuild.Dockerfile: Android command-line tools (SHA-256 pinned), API 35 platform/build-tools, platform-tools/ADB, JDK 17 and Gradle 9.9.2 (official SHA-256 pin).
- Added ReverseEngineering.Dockerfile: JADX 1.5.2 and APKTool 2.11.1 with SHA-256 verification before extraction/install.
- Added SecurityScan.Dockerfile: Semgrep 1.186.0, Gitleaks 8.30.0 and Trivy 0.76.2 with version/checksum pins.
- Added internal-only compose.mobsf.yml service template. Requires an immutable MobSF image digest from the operator; it is not API-connected.
- Extended typed worker operations to apk.decompile and apk.decode_resources; commands are fixed argument arrays, 300-second timeout, bounded logs, isolated output directories.
- Added tests for missing-tool behavior and fixed command argument lists.
- Extended CI to test worker safety, build the base image, syntax-check specialist Dockerfiles and validate the MobSF compose template.
- CI has not yet been confirmed passing. No image has yet been built/deployed in a real worker host; no app/backend gateway connection exists.
- No merge to main.


## Typed security scan operations — 2026-11-22
- Extended the worker request schema with source.semgrep, secrets.gitleaks, and filesystem.trivy.
- Security scans accept only a workspace-relative source directory; traversal and symlinks are rejected.
- Added limits of 5,000 files, 1 GiB scanned input, 300 seconds per tool, and 32 MiB JSON report.
- Gitleaks is invoked with full redaction. The API summary intentionally omits secret values; Trivy and Semgrep return bounded metadata rather than raw report payloads.
- Added tests for fixed scanner argument lists, symlink rejection, and secret-value omission; documented the operations in worker README.
- Latest code commit: 06e96d1322bce3d305b77c9c89beac3b5217ffde.
- GitHub Actions run 44983252503 (Tool worker checks) and 44983278836 (Agent core checks) were queued at the last check; results must be rechecked.
- No Docker image build has been confirmed locally, no worker host exists, and no mobile-to-gateway connection exists.
- Next: inspect CI results, fix any failures, then implement authenticated gateway/job broker and per-job disposable sandbox before exposing any tool operation to agents.


## Internal job broker foundation — 2026-11-22
- Added `backend/broker/job_store.py`: SQLite-backed typed job queue primitives, actor/workspace idempotency, immutable input SHA-256 fingerprint, short-lived one-job worker leases, lease expiry/retry limits, bounded result payloads, and actor ownership checks for job lookup/cancellation.
- The broker exposes no HTTP routes and is not connected to mobile or workers. It is a trusted-backend library only.
- Added broker tests for idempotency, operation allowlist, worker lease validation, completion, stale lease rejection, expiry/requeue, actor-only cancellation and bounded results.
- Updated Tool worker CI to run broker tests in a separate Python 3.12 job and trigger when broker files change.
- Gateway remains disabled: no identity provider, signed session validation, workspace ACL, artifact service, private worker channel, disposable worker launcher or production persistence deployment exists yet.
- REA (Reverse Engineering Anything) is treated as the reverse-engineering workflow/capability that orchestrates approved typed tools; it is not a standalone executable that can be installed. JADX/APKTool/MobSF remain backend worker tools, not APK-embedded packages.
- Latest CI for this new broker commit must be checked before claiming tests pass. No merge to main.


## Private artifact storage foundation — 2026-11-22
- Added `backend/broker/artifact_store.py`: streaming APK/source-ZIP ingestion, SHA-256 calculation, configurable size caps, server-generated UUID storage names, private file permissions, atomic writes, and actor/workspace-scoped metadata lookup.
- Files are not extracted on upload. APKs require an AndroidManifest.xml entry. Every new upload is quarantined; worker reads are denied until a trusted scanner marks the artifact approved. Rejected uploads remain inaccessible.
- Added 8 artifact-store tests for hashing, quarantine/approval, rejection, ownership isolation, malformed files, size limits, APK manifest checks and filename/path safety.
- Expanded broker CI to run queue, lease and artifact-store tests.
- This is a trusted-backend library only: no public upload/download routes, login, workspace ACL, scanner callback, artifact retention/deletion job, encryption-at-rest configuration or production volume exists yet.
- An artifact file was briefly committed to the default branch by mistake, then immediately deleted in a follow-up commit. The default branch's file tree is restored (no artifact-store source remains there); all intended implementation is on `work/universal-ai-assistant-foundation`. Do not merge the feature branch.
- Latest CI for the new commits must be checked; no test success is claimed until Actions reports completion.

- Architecture document updated with the quarantine-first artifact flow and remaining production requirements.
- Artifact-store CI run: https://github.com/merajxxxx987-sketch/Ml/actions/runs/44984168976. At last check both `broker-tests` and `worker-tests` were queued; no green result confirmed.


## Coordinated two-track continuation — 2026-11-22
- User clarified that work must continue in two parallel tracks: (A) Universal AI Assistant/app and agent features; (B) developer/reverse-engineering tools and worker infrastructure. These tracks must be coordinated through one shared typed integration boundary rather than treated as separate unrelated projects.
- Added `packages/agent-core/src/tool-execution.ts`: typed broker operation capability map for Atlas/Pixel/Forge/Sentinel/Skeptic, request validation for operation allowlist, agent capability, artifact SHA-256, workspace identity and risk/approval consistency. This is a client-side planning guard only; it does not execute tools or replace server-side authentication/authorization.
- Added `packages/agent-core/tests/tool-execution.test.mjs` covering allowlisted operations, read-only dispatch, digest validation, agent capability and risk escalation.
- Updated `docs/TOOL_EXECUTION_ARCHITECTURE.md` with Track A app roadmap, Track B tool roadmap, shared integration boundary and delivery gates.
- Existing Android SDK image failure remains unresolved at root-cause level: GitHub Actions run 44984168976 confirms worker tests, base image and reverse-engineering image succeeded, while the Android SDK image build failed and security scanner/MobSF steps were skipped. The exact failed step log fetch timed out; no speculative Dockerfile change is recorded as a confirmed fix.
- Latest run references 44985265391 (tool worker checks) and 44985265361 (agent core checks) were still queued at last status query. No green result is claimed for the new shared-contract tests. A workflow run lookup for the latest documentation commit returned no run.
- Both tracks remain on `work/universal-ai-assistant-foundation` under Draft PR #1. Do not merge to main, publish an APK, or claim live providers/worker deployment until the required checks and explicit release approval.


## Root-cause fix and parallel CI — 2026-11-22
- Retrieved the failed Android SDK image job log from Actions run 44984168976. Exact failure: `/bin/sh: 1: useradd: not found` at the final worker-user creation step; apt did not install Debian `passwd` package.
- Fixed `backend/worker/AndroidBuild.Dockerfile` by adding `passwd` to apt packages. Commit: `9610ff2e73ee10c42528458b3b8af0cf28daa4f2`. This is the evidence-based source fix; a fresh successful image build is still pending.
- Reworked `.github/workflows/tool-worker.yml` so worker tests/base image, reverse-engineering image, Android SDK image, security scanner image, MobSF compose validation and broker tests are independent jobs. A failure in one specialist image no longer skips all later image validations, and the jobs can run in parallel. Commit: `0e1f3ff1e106bf67c7e1a4fd4d4640a22b154e6e`.
- App Tools tab now renders the typed agent-to-tool capability mapping and explicitly labels worker execution as not connected. Commit: `70d1d567400bf85cf5a072d15896a1f2baf974b2`.
- PR #1 description updated with both workstreams, root-cause evidence, and remaining gates. Draft state retained; no merge.


## Artifact lifecycle milestone — 2026-11-22
- Added configurable artifact retention (30-day default) and an additive database migration for `expires_at`.
- Added actor + workspace scoped `delete_owned`: immediate access revocation, active scan lease invalidation, private object unlink and retained metadata tombstone. Repeated calls retry object cleanup and return whether this call newly revoked the artifact.
- Added bounded `purge_expired(now, limit)` for trusted scheduler use. It also retries cleanup of tombstones left by interrupted unlink operations.
- Added tests for owner deletion, cross-workspace denial, expiry purge and positive retention policy. CI has not yet confirmed these tests.
- No public API or scheduler was added; the mobile app cannot yet upload/delete artifacts or invoke cleanup. Physical erasure from SSD snapshots/backups is not guaranteed by unlink.

- App track update: Tools screen now displays the quarantine and 30-day default retention policy and clearly labels upload/delete/scheduler as not connected. This is a status surface only; it does not pretend the mobile app can yet manage artifacts.
- Follow-up CI runs for current artifact lifecycle tests and app changes: Tool worker run 44986315278 and Agent core run 44986315326 were queued at last check. No green result claimed.

## Follow-up bug audit — 2026-11-22
- Fixed artifact-expiry enforcement: expired artifacts are denied by worker reads even before a cleanup scheduler runs; expired quarantined artifacts cannot begin a scan, and an expired artifact cannot be approved by a late scanner callback.
- Hardened ZIP metadata validation to reject special filesystem entries (for example FIFOs/devices), not only symbolic links.
- Added regression tests for pre-scheduler expiry enforcement, expired scan denial and special ZIP entries.
- Fixed a JobStore idempotency edge case: uppercase and lowercase representations of the same SHA-256 now normalize before comparison.
- Hardened JobStore runtime validation for worker identity/error codes and rejected non-finite JSON results such as NaN; added regression tests.
- Hardened the client-side tool-request planner against malformed runtime values and unknown approval states; added regression tests. This remains a planning guard, not server authorization.
- Latest commits for this pass are on the same feature branch. GitHub Actions runs are queued; do not claim the new tests or image builds passed until their runs complete.
- No gateway, scheduler, scanner adapter, live provider or agent execution, deployment, APK publication or merge to main has been enabled.

- Added same-branch workflow concurrency groups with cancellation of superseded runs to prevent every rapid commit/PR event from accumulating duplicate queued builds.
- Remaining audit limitation: scanner and decompiler child processes still need production-enforced per-job disk/CPU/RAM and network-egress limits; the current worker is not a complete sandbox. Do not expose it publicly.
- Hardened mobile task-history hydration: persisted JSON is validated before rendering, malformed storage no longer crashes the task list or gets silently overwritten on load, and invalid entries are skipped with a warning.

## Transactional audit wiring — 2026-11-22
- Refactored AuditLog to expose schema initialization and append-in-transaction helpers so a domain state change and its audit event can commit or roll back together in one SQLite database transaction.
- JobStore now records create, lease, start, success/failure, cancellation and lease-expiry transitions in its own hash-chained audit_events table.
- ArtifactStore now records ingest, scan start, approve/reject, owner revocation and retention-expiry transitions in its own hash-chained audit_events table.
- Added tests asserting event order, resource scope and hash-chain integrity for both stores.
- This is per-database audit coverage, not yet a unified cross-database stream or external immutable archive. File unlink after revocation/expiry remains a separate filesystem operation and cannot be claimed as transactionally atomic.
- CI must verify the latest commits; no tests are claimed passed until Actions completes.
- Additional scanner callback hardening: artifact ID, scan-job ID, lease token and result types are validated before hashing/comparison; malformed callback values now return a controlled validation error. Regression tests added.

\n\n## Audit transaction regression coverage — 2026-11-22
- Extended `backend/broker/tests/test_audit_log.py` with a rollback regression: when a simulated domain operation fails after an audit insert in the same SQLite transaction, the audit row must roll back too.
- Existing audit tests already cover allowlisted events, bounded details, workspace-scoped pagination, append-only update/delete triggers and hash-chain tamper detection.
- This is test coverage only; CI has been triggered by the new commit and must be checked before calling it passed.
- Latest test commits: `867936224cdc8641b90dd2707d35981d9f43019a` (rollback atomicity) and `44792468db3dc8c9e02084ee0df6f8b60eb145b8` (reject non-finite audit details).


## Cross-chat resume checkpoint — 2026-11-22 (latest)
This section is the authoritative handoff point. If the user opens a new chat/tab and asks to continue this project, read this file first, then inspect the current feature branch and PR before editing. Do not ask the user to repeat the project history.

### Current repository state
- Repository: `merajxxxx987-sketch/Ml`
- Active branch: `work/universal-ai-assistant-foundation`
- Draft PR: https://github.com/merajxxxx987-sketch/Ml/pull/1
- Latest checkpoint/documentation commit at time of writing: `fc08bc9c49247d8cf8ee63c639d7d6f115d32f42`
- Latest implementation commits in this pass: `c86b069bb4903e1cf07903ac26706b0e6211b655` (safe no-follow open + regular-file check + rehash) and `816d72fd88a6c7cf192c1ab827f2b9b918d38a84` (post-approval tamper and symlink regression tests).
- Audit regression commits: `867936224cdc8641b90dd2707d35981d9f43019a` (rollback atomicity) and `44792468db3dc8c9e02084ee0df6f8b60eb145b8` (reject non-finite audit payload).
- Main is unchanged; PR is not merged. Do not merge or publish an APK without explicit user approval.

### Work completed in the latest step
- `ArtifactStore.open_for_worker` no longer uses a path check followed by ordinary `Path.open`. It opens with `os.open(O_RDONLY | O_NOFOLLOW where available)`, checks the opened descriptor is a regular file, streams SHA-256 over the opened descriptor and compares it with the approved digest before rewinding and returning it.
- Added tests that mutate an approved artifact after scanning and replace its stored path with a symlink; worker access must reject both.
- Updated broker README with the open-time integrity controls and limitations.
- Earlier in this session, audit tests were extended for same-transaction rollback and non-finite audit details.
- These are committed source/tests, not yet verified as passing CI. Never claim green until Actions confirms.

### CI status / verification rule
- Older runs `44987643098`, `44987643083`, and `44987637490` were observed cancelled due to same-branch concurrency; one MobSF compose job was queued at the snapshot. These are not successful test results.
- Check Actions for the latest branch head before continuing. If no run exists, trigger/re-run through supported GitHub UI/API tooling if available; do not infer success from commits.
- Run broker tests in CI: `python -m unittest discover -s tests -v` from `Universal-AI-Assistant/backend/broker`. Check Python import mode because tests use the workflow's working directory and direct imports.
- Worker Docker images have not been confirmed built/deployed on a real host. No worker host or production sandbox exists.

### Next implementation sequence
1. Check latest PR head and Actions jobs/logs; resolve failures first.
2. Add a trusted retention scheduler wrapper for `ArtifactStore.purge_expired`: bounded batch, single-run lock/lease, explicit result summary, no public endpoint or unauthenticated trigger; ensure scheduler events are auditable and retries are safe.
3. Add scheduler tests for overlapping runs, bounded batches, crash/retry cleanup and audit behavior.
4. Add scanner adapter contract that binds exact artifact ID + SHA-256 + scan job/lease identity; only trusted backend can call it. Preserve current scan lease and digest checks; never accept arbitrary client callback.
5. Add archive-bomb and malformed ZIP hardening tests; keep archives unextracted at ingestion.
6. Continue Track A in parallel: server-side provider abstraction and typed task API design, but do not expose gateway routes until signed identity/session validation and workspace ACL exist. Never put provider secrets or worker tokens in the mobile app.
7. Keep both tracks coordinated through the shared typed operation contract; update this checkpoint after every meaningful milestone.
8. No merge to main, no APK release/publication, no public gateway, and no claims of live AI/provider execution until verified and explicitly approved.

### Project status truth
- Mobile UI and agent/tool metadata/planning foundations exist; local task queue is not real AI execution.
- Backend worker, job broker, private artifact store, retention primitives and per-database audit chain exist as libraries/templates, not a deployed service.
- No live provider integrations, authenticated mobile gateway, production worker deployment, public upload API, scheduled retention service, end-to-end user flow or final APK/device verification is complete.
- Keep the two workstreams explicit: (A) assistant/app/agents, (B) developer/reverse-engineering tools/backend.
- The earlier overall progress estimate was roughly 35% and 3–6 months remaining for one developer working steadily; it is a rough estimate, not measured telemetry. Reassess only when substantial milestones change.


### CI retry update — 2026-11-22
- Workflow runs for the artifact-integrity commit: Tool worker run `44988211866`; Agent core run `44988211993`.
- The initial attempts were cancelled by rapid same-branch updates. A retry attempt has queued the reverse-engineering image job (`137103491991`) and Agent core mobile typecheck (`137103528061`).
- Other jobs in those runs still show cancelled; the retry API returned a 403 for additional jobs because the containing run was already active. Recheck statuses before claiming tests pass. Broker-tests job from that run was cancelled and still needs a successful run.
- Latest checkpoint commit is newer than the code-triggered run because checkpoint/docs commits do not match all workflow path filters. The tested source commit is `816d72fd88a6c7cf192c1ab827f2b9b918d38a84`.


## Retention scheduler and purge-queue correction — 2026-11-22
- Fixed a purge starvation bug: previously every completed `deleted` tombstone remained eligible forever and could consume every bounded batch. Successfully unlinked objects now have `storage_key=''`; tombstone metadata remains, but completed rows no longer re-enter the purge queue.
- Failed/interrupted unlink remains retryable because the storage key is cleared only after unlink succeeds. Repeated owner deletion safely handles already-cleared keys.
- Added `backend/broker/retention_scheduler.py`: trusted-backend wrapper with a SQLite single-runner lease, bounded batch size/count, lease renewal/release and explicit summary. Overlapping runs are rejected; a crashed run can be retried after lease expiry. No public endpoint or deployed cron/scheduler is enabled.
- Added scheduler regression tests for overlap rejection, bounded batches, crash/unlink retry, tombstone starvation and invalid limits; added repeated-delete/tombstone regression coverage.
- Latest implementation commit sequence: purge-queue correction `5e54e8084b12f197e462d0836cd1e4e75d64bec8`, scheduler `19c861c51d8724f9ba2715cee028fcf7fc2157c2`, scheduler tests `f36fe2b09335adf667c1520b9e8a158449b5115c`. A follow-up combined correction/checkpoint commit is pending.
- CI runs on earlier rapid commits were cancelled by same-branch concurrency; latest workflow attempts for commit `380c15586b62c85e27654f1644dfb38027a8177b` were queued at the last poll. Recheck CI on the final combined commit; no tests or image builds are claimed passing yet.
- Scheduler is not deployed, and physical unlink is not a guarantee of erasure from snapshots/backups. Gateway remains disabled.


## Tombstone key schema compatibility correction — 2026-11-22
- Before the final CI run, reviewed the existing `storage_key UNIQUE NOT NULL` constraint and corrected the completed-object marker: it is now a unique `deleted:<artifact_id>` sentinel, not an empty string. This avoids collisions when multiple artifacts are deleted while keeping completed tombstones out of purge batches.
- Owner deletion remains idempotent for already-cleared tombstones; failed unlink leaves the original object key for retry.
- Combined correction is committed separately after the retention scheduler implementation. Recheck the branch head and CI; only the latest head's results count.


## Final handoff for this continuation — 2026-11-22
- Current retention implementation commits: `5e54e8084b12f197e462d0836cd1e4e75d64bec8` (purge queue starvation fix), `19c861c51d8724f9ba2715cee028fcf7fc2157c2` (leased scheduler), `f36fe2b09335adf667c1520b9e8a158449b5115c` (scheduler tests), `397c95e1ec8eb6e5504aa0a4a2afea77b914fea5` (combined retention correction/docs), `75927ff1da19b86005168cb8891c921ac578fd9e` (unique tombstone-key schema compatibility), and `bff8e102db0251a077cc3f0190881cad2ab57c25` (order-independent bounded-batch test).
- The completed-object marker is the unique `deleted:<artifact_id>` sentinel, not an empty storage key. Existing `storage_key UNIQUE NOT NULL` is preserved.
- Latest code CI before this checkpoint-only handoff: Tool worker run `44988800617`, Agent core run `44988800618`; both were queued and no passing result had been confirmed. A checkpoint-only commit may create a newer Agent core run; always check the newest branch-head run before claiming CI success.
- The editing runtime cannot reach GitHub from its shell, so local clone-based test execution was unavailable. GitHub Actions is the verification source; do not infer success from committed tests.
- Continue from the branch head and inspect newest Actions runs. Do not merge, publish APK, expose gateway, or claim deployed scanner/scheduler/provider integrations.


## CI duplicate-trigger correction — 2026-11-22
- Identified why recent CI queues accumulated duplicate runs: both workflows triggered on `push` and `pull_request` for the same open PR branch, while the concurrency group used different ref formats for the two events.
- Removed the redundant `push` trigger from both workflows while the active feature work is covered by Draft PR #1; retained `pull_request` and `workflow_dispatch`.
- Normalized concurrency grouping to `github.event.pull_request.head.ref || github.ref_name`, so future event types for the same branch share one concurrency group.
- This reduces duplicate runner demand; it does not guarantee immediate runner availability. Recheck the newest PR-triggered runs after this commit.


## Parallel continuation milestone — scanner adapter + provider contract — 2026-11-22
- Track B: added `backend/broker/scanner_adapter.py`, a trusted-backend adapter contract. It obtains a one-use scan lease, opens the exact quarantined bytes only for the matching job/token, verifies the bytes against the stored SHA-256 before scanning, validates the scanner's measured digest and engine/version, then consumes the lease. It does not accept scanner callbacks or executable arguments from clients.
- Added `ArtifactStore.open_for_scanner` with lease/job/token/expiry/state checks, no-follow open where supported, regular-file verification and digest rehash. Added `abort_scan` so failed or mismatched scans revoke only their matching lease and emit `artifact.scan_failed`; the artifact remains quarantined for retry.
- Audit allowlist now includes scanner failure. Successful scan audit details include scanner engine ID/version. Added adapter tests for exact bytes, approved/rejected results, digest mismatch, scanner exception/retry, tamper detection and wrong lease.
- Track A: added `packages/agent-core/src/provider-contract.ts` and tests. Defines Gemini/Qwen/Groq/OpenRouter typed task/message/result contracts, bounded input/output validation, and fallback only for rate-limit/unavailable/timeout. It deliberately carries no API key, bearer token, URL or arbitrary headers. Provider adapters and secret loading remain server-only and are not live yet.
- GitHub Actions exposed a pre-existing mobile typecheck failure: `App.tsx` imported `TaskStatus` from `commands.ts`, whose union omitted the orchestrator's legitimate `blocked` state. Fix moved the import to `orchestrator.ts`; this is an evidence-based type error correction.
- The agent-core unit job passed on run `44989482685`, while mobile-typecheck failed on that earlier merge ref due to the `blocked` type mismatch. The latest fixes were committed after that run; rerun and confirm before claiming green.
- README formatting corrected: removed a literal escaped newline in the artifact lifecycle section.
- Latest commits: scanner adapter `a0e7dcb4f3ae95be58315a023e373a9601dc37df`; provider contract `16171f5800fb532ae8f3f4b3fd45fb1afda83807`; scanner audit/test hardening `70e00f5b2043f8610edd2312dd4be67d360e0e06`; mobile typecheck correction is included in the next combined commit.
- No live scanner service, provider integration, identity/gateway, worker deployment, APK publication or merge to main.


## CI-discovered regression test corrections — 2026-11-22
- Latest broker test run exposed two test-fixture defects, not production implementation failures:
  1. The wrong-token test supplied `wrong-token` (11 chars), which correctly fails early token-shape validation with `ValueError`; changed the forged token to a 32-character value so the test reaches constant-time lease-token comparison and expects `InvalidScanAttestation`.
  2. The audit tamper test rewrote default details JSON `{}` to the identical `{}`, so no tampering occurred. Changed it to a different valid JSON payload `{"tampered":true}`, ensuring hash-chain verification is actually tested.
- CI run `44989754338` broker-tests executed 57 tests; 55 passed, these two test fixtures failed. Scanner adapter's seven tests and retention scheduler tests all passed in that run.
- Latest test fixture corrections committed in the next change; recheck CI for the branch head.


## Mobile provider readiness surface — 2026-11-22
- Home now shows the supported provider family (Gemini/Qwen/Groq/OpenRouter) and clearly separates the implemented typed contract from unavailable live execution. It explicitly states that credentials stay server-side and tasks remain local.
- No provider keys, login, gateway routes or provider execution were added to the mobile app.


## Worker image root-cause corrections from latest CI — 2026-11-22
- Latest CI run `44989921077` confirmed broker-tests passed, but specialist image logs exposed two concrete Dockerfile issues:
  - Android SDK image did install Debian `passwd`, but its custom PATH omitted `/usr/sbin` and `/sbin`; `useradd` therefore remained unresolvable. Added both system sbin directories to the Android image PATH.
  - Security scanner image downloaded Trivy as `/tmp/trivy.tar.gz` but checked a checksum manifest entry naming `trivy_0.76.2_Linux-64bit.tar.gz`; changed the download/extract/remove path to the exact manifest basename. Also added `passwd` so the final non-root user creation step is available.
  - Base worker image now explicitly installs `passwd` too, preventing the same final `useradd` failure on slim Debian.
- Security scanner build had already verified Semgrep/Gitleaks setup and the Trivy checksum manifest itself; failure was at the archive filename lookup, not a checksum mismatch.
- Android image failed at the final user creation step; package was present but PATH hid `/usr/sbin/useradd`.
- These are source-level fixes based on exact CI logs; fresh image builds are still required before calling them resolved.


## Latest coordinated work handoff — 2026-11-22
### Track B — scanner, artifacts, worker infrastructure
- Added `backend/broker/scanner_adapter.py`: trusted server-side scanner contract obtains a one-use scan lease, opens only exact quarantined bytes for the matching scan job/token, re-hashes before scan, validates verdict + measured SHA-256 + engine/version, consumes the lease on success, and aborts/revokes the matching lease on scanner error or digest mismatch.
- `ArtifactStore.open_for_scanner` uses no-follow open where supported, regular-file validation and SHA-256 recheck. `abort_scan` emits allowlisted `artifact.scan_failed`; successful approval/rejection audit records scanner engine/version. No client-supplied callback or command.
- Added scanner adapter tests for approved/rejected results, exact byte stream, digest mismatch, failure retry, tamper detection, wrong job/token and scanner identity audit.
- Worker scanner report parser now validates Semgrep/Gitleaks/Trivy JSON structures and returns controlled 422 errors for malformed reports. Gitleaks stderr is suppressed to prevent raw scanner diagnostics from accidentally disclosing secret material.
- Retention Scheduler, tombstone queue starvation fix, unique `deleted:<artifact_id>` key and retry/overlap tests remain in place.
- Fixed CI image roots from exact logs: Android custom PATH now includes `/usr/sbin:/sbin`; base/security images install `passwd`; Trivy downloads to the exact checksum manifest basename.
- Current Tool worker Actions run `44990101943` on code commit `a2c2c7c501c78642d4cb7228ebf0d606703b42fa`: all six jobs passed — worker tests/base image, Android SDK image, JADX/APKTool image, Semgrep/Gitleaks/Trivy image, MobSF compose validation and broker tests. Broker tests passed, including scanner adapter and retention scheduler tests.
### Track A — AI assistant / app
- Added `packages/agent-core/src/provider-contract.ts` for Gemini/Qwen/Groq/OpenRouter task requests/results, strict bounds, and fallback only on transient rate-limit/unavailable/timeout failures. No secrets or API URLs in mobile contract; no live provider adapter yet.
- Mobile Home displays provider readiness without claiming live execution. Local task queue remains local.
- Fixed App.tsx TaskStatus import to use orchestrator's union (includes `blocked`) and set `allowImportingTsExtensions` in mobile tsconfig so shared TypeScript source imports typecheck.
- Agent core unit tests passed on latest run `44990101958`; mobile typecheck, Android JS export and native prebuild also passed. Debug APK build step was still in progress at last poll; check run before claiming APK built or artifact uploaded.
### Latest branch / CI
- Code commit: `a2c2c7c501c78642d4cb7228ebf0d606703b42fa`.
- Tool worker run `44990101943`: success, all jobs.
- Agent core run `44990101958`: unit-tests success; mobile typecheck/export/prebuild success; APK build still running at last check.
- A docs-only checkpoint commit follows with `[skip ci]` to preserve the code verification run and avoid cancelling the Android APK build. No code changes are included in that checkpoint-only commit.
- Draft PR #1 remains open. No merge to main, no deployment, no public gateway, no live scanner service/provider, no APK release or physical-device validation.
### Next tasks
1. Recheck Agent core run `44990101958` for debug APK build/upload result.
2. Add actual isolated scanner backend implementation (e.g. MobSF integration) behind the trusted scanner protocol; no service URL/token in client.
3. Design and implement signed-session identity + workspace ACL before any gateway route.
4. Implement server-side provider adapters/secret storage and authenticated task API; keep client provider contract shared.
5. Add per-job disposable sandbox, enforced CPU/RAM/disk/egress limits and cancellation; only then connect app Tools/Tasks to gateway.
6. Update this checkpoint after each meaningful milestone. Do not merge/publish without explicit approval.


## Workspace ACL milestone — 2026-11-22
- Verified Agent Core run `44990101958` completed successfully: unit tests, mobile typecheck, Android JS export, native prebuild, installable debug APK build and artifact upload all passed.
- GitHub Actions artifact: `universal-ai-assistant-debug-apk`, artifact ID `14742040185`, 38,214,352 bytes, SHA-256 `a26f1e7b0a65c6dcbdf1f20d2c410d316fb14e54414b45df5cb6f3fb377348d7`. Artifact expires 2026-11-29. This is a CI debug artifact, not a release-signed APK or physical-device tested build.
- Tool worker run `44990101943`: all six jobs passed, including worker/base, JADX/APKTool, Android SDK/Gradle/ADB, Semgrep/Gitleaks/Trivy, MobSF compose validation and broker tests.
- Added `backend/broker/workspace_acl.py`: trusted workspace membership primitives with owner/admin/member hierarchy, owner bootstrap from a verified principal, role-gated member grant/revoke, and ownership-protection rules.
- Added `backend/broker/tests/test_workspace_acl.py`: coverage for non-member denial, role escalation prevention, admin restrictions, owner protection, revocation and expired/malformed session expiry.
- Updated broker README with the identity trust boundary. The ACL module intentionally does not verify JWT/OIDC signatures; a real configured session verifier must validate signature, issuer, audience, expiry and revocation before producing a principal. No login, identity provider, gateway route or mobile connection is enabled.
- New ACL commits: `eaa588cf769b88893aa03b1d1e541d14317b02c3` (implementation), `75bd5dc7f26c468abe3e732d69ad66417c8f8419` (tests), `4a11431fa27069409f0745de58c1a20feea3fd19` (README). Recheck the newest broker CI run after the checkpoint update.
- Draft PR #1 remains open; main unchanged; no deployment or release publication.
- Next: verify ACL CI; implement a concrete server-side signed-session verifier using a supported OIDC/JWKS provider and issuer/audience configuration; then add authenticated gateway routes only after identity/ACL integration tests. In parallel, implement MobSF scanner backend behind the scanner protocol and add resource-limited disposable worker execution. Keep all service credentials server-side.


## ACL hardening follow-up — 2026-11-22
- Additional review found an indirect privilege-demotion path: an admin could attempt to demote another admin by calling the grant/upsert method, and an owner could demote another owner through the same path even though direct revocation was blocked.
- Fixed `WorkspaceACL.grant_member`: only an owner can change an existing admin's role; an owner record cannot be demoted through member grants. Added regression tests for both paths.
- Latest ACL source/test commits: `7065aaa1b3296f18e363009940a00e21ad46ec5d` and `cd9f4ebf95dd7ef2c5566aae8ec12e29661fd507`.
- The newest broker workflow must run against the final branch head before ACL code is considered verified. The APK artifact and tool-worker CI results recorded above are independently verified and unchanged.


- Final ACL review also moved role authorization and grant/revoke mutations into the same SQLite `BEGIN IMMEDIATE` transaction, closing a time-of-check/time-of-use window where membership could change between authorization and mutation. Workspace bootstrap now explicitly commits/rolls back and closes its connection. Commit: `14663e4af9395ebf41ea029024416951da577442`.
- Re-run broker CI against the latest PR head; until then, the new ACL implementation and regression tests are committed but not yet CI-verified.


## Bug-fix and next-step progress — 2026-11-22
- Fixed an ACL persistence footgun: `WorkspaceACL(":memory:")` previously appeared to initialize but every operation opened a new, unrelated SQLite in-memory database. It now fails fast with a clear error; a regression test covers it.
- Fixed an ACL connection lifecycle leak: schema initialization used SQLite's connection context manager, which commits/rolls back but does not close the connection. Added a close-guaranteeing context manager for initialization.
- Restricted the workspace ACL SQLite file to mode `0600` and added a regression test for its file permissions.
- Hardened scanner error handling: a failure while aborting/revoking a scan lease or recording the cleanup audit event no longer masks the original scanner exception. Added a regression test for cleanup failure.
- Recent bug-fix commits: `89e5c0f0483072d4b7cf58d5c05ee414bd853cf0`, `7feec00bf8443fd86e1f287f2d010a2fc3c1b9a2`, `f298f7fb26e7eebd29227538e1f595d8048e4d14`, `742432ef19d3bd57ea10d6392319369bc0b50ef4`, `2336b0b624c36c81c2bb8374b34ca8fd7f03da10`, `c55099f580acc3bbf9da3f6feb5c9652edeb88f1`, `0bead9f451ae7577991c4e2988aecc3e9c480fbe`.
- These are source and regression-test changes; CI has not yet reported a run for the latest commits, so do not mark them verified until broker-tests completes.
- MobSF is still only an internal compose template. No real scanner endpoint, API key, HTTP integration or service deployment was added. The next safe implementation step is a server-only MobSF client with strict TLS/internal-host policy, bounded upload/report sizes, timeouts, and tests against a fake HTTP transport; only then wire it into `ArtifactScannerAdapter`.


- CI follow-up for latest bug-fix source commit `0bead9f451ae7577991c4e2988aecc3e9c480fbe`: Tool worker run `44992080845` broker-tests and mobsf-compose jobs completed successfully. Remaining image/worker jobs were still running at the last poll. Agent Core run `44992080851`: unit-tests passed; mobile-typecheck/build pipeline still running. Do not call the entire workflows green until all jobs finish.


## MobSF client implementation milestone — 2026-11-22
- Added `backend/broker/mobsf_client.py`: server-only MobSF REST client for upload → scan → JSON report. Uses verified HTTPS only, exact hostname allowlist, no redirect following, Authorization header, bounded upload/response sizes, request timeouts, disk-backed multipart staging and chunked HTTPS transmission.
- Computes SHA-256 over the staged APK and compares it with the artifact lease digest **before sending any bytes to MobSF**. Validates the upload response hash shape, returned filename and APK scan type; rejects malformed/error JSON and oversized responses.
- Added `backend/broker/mobsf_backend.py`, which implements the trusted `ScannerBackend` contract and returns a digest-attested `ScannerVerdict`. A server-side verdict policy and explicit engine version are mandatory; no arbitrary default mapping from MobSF score to approval is assumed.
- Added fake-transport tests in `tests/test_mobsf_client.py` and `tests/test_mobsf_backend.py` for upload/scan/report ordering, auth header, HTTPS/host allowlist, size limits, digest mismatch before network, report validation, upload attestation and explicit verdict policy.
- Updated broker README with runtime composition guidance. No new Python dependency is required.
- Commits: MobSF client `74a5a05da8d98dc0964c3ad28b6d4b1933fcb8ca`; digest binding `f35bf0bbcd4c0424a24cd86075e494b6945f4646`; client tests `bf8658fc6ee9c3668a27c471bdb342c1c8976281`; backend bridge `a09d5d3e25d681f043b29461e89f67250a50c6ea`; bridge tests `42d33c3ae59eb0a4e11b1f78ecb41ec17828fc9f`; fixture corrections `8a8694935d779e294a33a2c9460bdd638051c471`, `83b2a94f065c103f37ce82fade872cae6913c24b`; pre-upload digest guard `abcc0acf1a189b27151b768209cd9ff535dad052`; README `3714e4cd17715d614424819d4457b8bc28931f57`; additional regression tests `50db6835f96d9ddaee12301439da4ccfd30b2c8e`.
- The prior Tool Worker run `44992080845` has now completed with all six jobs successful. Prior Agent Core run `44992080851` passed unit tests, but the mobile job was cancelled; no latest successful APK result is claimed for that run. These prior CI results predate the MobSF client code and do **not** verify it.
- Important integration boundary: MobSF compose remains internal-only and has no TLS configured. Before live composition, deploy an internal TLS endpoint/proxy with a trusted certificate, join the broker to the private scanner network, load the API key from a server-side secret manager, and inject `MobSFScannerBackend` with an explicit reviewed verdict policy into `ArtifactScannerAdapter`. No live MobSF service, credential, gateway route or public endpoint is configured.
- The client intentionally does not blindly retry POSTs because a lost response can leave a scan created remotely. The broker adapter revokes the one-use local lease on failure; job retry can resubmit, while MobSF orphan records require operational cleanup.
- **Next:** run the complete broker test suite on this branch head; fix any CI failures; then add a composition/configuration factory that reads secrets only server-side and proves that a misconfigured or non-TLS MobSF endpoint fails closed. Do not deploy or connect mobile gateway until TLS, secrets, host allowlist, verdict policy and private network are configured and reviewed.


## MobSF configuration and API hardening — 2026-11-22
- Added `backend/broker/mobsf_config.py`: trusted server-only configuration factory reads `MOBSF_BASE_URL`, `MOBSF_API_KEY`, exact `MOBSF_ALLOWED_HOSTS`, and pinned `MOBSF_ENGINE_VERSION`; bounded upload/response/timeouts are configurable. Missing or unsafe configuration fails closed without echoing secrets.
- Added `build_artifact_scanner(...)` to compose the configured MobSF backend with the existing one-use ArtifactScannerAdapter. The verdict policy remains an explicit trusted server dependency; no implicit score threshold is installed.
- Reviewed MobSF REST API parameter contract and corrected `/api/v1/scan` to include `hash`, `scan_type=apk`, sanitized `file_name`, and `re_scan=0`. Added regression assertions for these fields.
- Added validation rejecting CR/LF/control characters in API key header values and malformed artifact digest formats before staging/upload. Upload uses the upload timeout; scan uses the longer scan timeout.
- Added five config tests covering server env composition, missing settings, non-TLS/wildcard host rejection, invalid limits, and composition with ArtifactScannerAdapter. Added client tests for header injection and scan parameters.
- Latest source commits in this phase: digest-format validation `1f9c34cd73a9a33e5fb926ec2c70f59af20c3216`; configuration factory `92e2ea2de840b00604becf1746031c298f83c890`; configuration tests `f40ade345332bdcf4356066123a0a75b57b2fd89`; required MobSF scan fields `b639e30ab32be8ccfa6f89bda822cfeebef169c2`; scan parameter test `603d9fb00ce664dc8ab111b4183e98c6729905ec`; header validation `7b715dccb706105b015e865dac8e27bd0f48395f`; header regression test `12b195ab54b54988b7b4de9662a7199c7deb5e5d`.
- Tool Worker run `44992874796` broker-tests passed **86/86 tests** on the PR merge ref, including all new MobSF client/backend/config tests. MobSF compose validation also passed. Worker tests and specialist image builds were still running at last poll.
- Agent Core run `44992874911`: unit tests passed; mobile typecheck/build job was still running at last poll.
- Broker README now documents server environment variables and the private TLS/secret-manager runtime boundary. No real MobSF URL, API key, live service or production verdict policy has been configured. The backend composition factory exists but is not enabled in a deployed service.
- Current MobSF API evidence: official MobSF routes expose `/api/v1/upload`, `/api/v1/scan`, and `/api/v1/report_json`; API scan requires scan hash, scan type and filename. See MobSF source/API references in the conversation for details.
- Next: wait for all jobs in runs `44992874796` and `44992874911`; fix any CI failures. Then review the pinned MobSF image digest/version and TLS network topology before any live service deployment. Do not merge, deploy, or enable gateway without explicit approval.


## MobSF ArtifactStore end-to-end regression — 2026-11-22
- Added an end-to-end fake-transport test that creates a structurally valid APK, ingests it into the real quarantine-first `ArtifactStore`, runs the real `ArtifactScannerAdapter` with `MobSFScannerBackend`, verifies the staged/uploaded digest and completes the approval transition using a fake MobSF HTTP transport.
- This covers the complete local chain: artifact ingest → one-use scan lease → exact quarantined APK stream → MobSF upload/scan/report contract → explicit verdict policy → digest-attested scanner verdict → artifact approval/audit. No live MobSF service or credentials are involved.
- Test commit: `50f6488ba987eb8497dd4db4142a398765bf7ae1`.
- Latest Tool Worker run for this code commit: `44992956617`; broker-tests and other worker/image jobs were running at last poll. Agent Core run `44992956600`: unit tests passed; mobile typecheck/build was still running. Do not claim the new end-to-end test has passed until the broker job completes.
- The previous branch merge-ref CI run `44992874796` did pass 86/86 broker tests, including MobSF configuration/client/backend tests, but predates this new end-to-end test.
- Continue polling `44992956617` and `44992956600`; fix any failures before adding further integration. MobSF remains unconfigured and not deployed.


## Internal MobSF TLS edge template — 2026-11-22
- Added `mobsf-tls.conf`: Nginx TLS 1.2/1.3 reverse-proxy template for the MobSF REST API, with 256 MiB upload cap, bounded connect/send/read timeouts, and upstream restricted to the internal MobSF service.
- Extended `compose.mobsf.yml` with an optional `mobsf_tls` service. MobSF and Nginx share only an `internal: true` Docker network; neither publishes a host port. Both images must be operator-supplied immutable digest references. TLS certificate, private key and Nginx config are read-only bind mounts with host-path auto-creation disabled.
- Updated worker README with broker TLS trust, certificate SAN/DNS alignment, required environment variables and private-network attachment requirements. Updated CI compose validation to require both image digests and TLS file paths.
- Upstream Docker Hub currently lists MobSF `v4.6.9` with distinct amd64/arm64 digest prefixes, but the accessible listing exposes only shortened digest prefixes, not the full 64-character manifest digest. Therefore no fabricated digest was committed; operators must resolve and verify the complete digest for the target architecture before enabling the profile. MobSF official docs confirm the published Docker image and static-analysis startup flow. See <https://hub.docker.com/r/opensecurity/mobile-security-framework-mobsf/tags> and <https://github.com/MobSF/docs/blob/master/running_mobsf_docker.md>.
- This remains deployment configuration only: no TLS certificate/private key, image digest, MobSF API key, broker network attachment or live endpoint is configured. No live scan has been run.
- CI to verify: latest Tool Worker run before this change `44992956617` had all six jobs successful; Agent Core run `44992956600` had unit tests successful and Android debug APK build still running. Re-poll both after this commit.


## MobSF internal TLS proxy follow-up — 2026-11-22
- Added `backend/worker/mobsf-tls.conf`: internal Nginx reverse proxy, TLS 1.2/1.3 only, 256 MiB request cap, bounded timeouts, streaming request proxying, and private upstream `mobsf:8000`.
- Extended `compose.mobsf.yml` with `mobsf_tls`; MobSF and proxy share the named `uaa_mobsf_scanner_internal` Docker network (`internal: true`). Neither service publishes a host port. Broker deployment must explicitly attach to this network and connect to `https://mobsf.internal:8443` with a trusted certificate whose SAN matches the configured hostname.
- Proxy drops all capabilities except SETUID/SETGID needed for Nginx worker privilege drop; read-only root filesystem and tmpfs runtime/cache paths. TLS cert, private key and config are read-only bind mounts with host-path auto-creation disabled.
- CI compose validation now requires immutable MobSF and Nginx image references and required TLS file paths. On PR head `b4c26e8a1537197cccaff44ef438bdf09b1c5bd6`, Tool Worker run `44993331065`: broker-tests passed, MobSF/TLS compose validation passed; worker tests and specialist image builds were still running at last poll. Agent Core run `44993331074`: unit tests passed; mobile dependency installation was still running before typecheck and APK build.
- The Docker Hub page lists MobSF `v4.6.9` but the accessible page only displays shortened per-architecture digest prefixes. No incomplete or guessed digest was committed. Full 64-character digest must be resolved from the registry and verified for the target architecture before runtime.
- No MobSF image has been pulled/deployed by this workflow, no certificate/key/API key exists in repo, no broker network attachment or live endpoint has been provisioned, and no live scan has been run. Do not merge, deploy, or publish without explicit approval.
- Resume from PR #1 and this branch head; continue polling the latest runs, inspect failures, then verify the full upstream image digest and review TLS runtime before any deployment.


## Full-code bug audit — first pass — 2026-11-22
- Reviewed all 62 changed PR files by filename and patch, including mobile UI, agent-core contracts/orchestration/security, broker stores/ACL/audit/retention/scanner, worker endpoints/tests, Dockerfiles and CI workflows.
- Fixed mobile local-history data-loss edge case: if stored task history contains malformed entries or duplicate IDs, the app now displays valid entries but pauses writes so the original persisted data is not silently overwritten. Creating a new task no longer overrides the storage-safety decision. New task IDs include a per-update sequence component to avoid same-millisecond collisions.
- Fixed worker APK validation gap: every APK operation now checks the ZIP container entry limit and requires a root `AndroidManifest.xml`; previously an arbitrary ZIP renamed to `.apk` could reach JADX/APKTool. Added regression coverage for inspect/decompile/decode_resources.
- New code commits: `dd4202b87973ee4353595fac1d62c1399674373f` (mobile persistence) and `baaea945bd55aa43a5aef1ff83e3040dcb8bdda8` / `aebaec653a5f4902ef59cce9dc0ace0113170352` (APK manifest validation + tests).
- New PR-head CI runs: Tool Worker `44993676867`, Agent Core `44993676872`. At checkpoint time: broker tests and MobSF Compose validation passed; worker tests and three specialist image builds were still running; Agent Core unit tests passed and mobile Gradle debug APK build was still running. Wait for these current-head runs before marking fixes verified.
- Remaining high-priority pre-production finding: worker subprocesses still lack enforced per-job CPU, memory, disk/output and egress quotas or a disposable per-job container/VM. Fixed command arrays and timeouts are not a sandbox; APK decompilers and scanners process attacker-controlled input. Do not expose worker publicly or accept untrusted uploads for execution until launcher/cgroup/VM isolation and quotas are implemented.
- Cancellation currently revokes the broker lease but does not signal/kill an already-running subprocess; a trusted worker launcher needs a cancellation channel and process-group termination.
- Public-repository privacy blocker remains: root `SPIDER-Android-main.zip` includes legacy `UNIVERSAL_AGENT/USER_PROFILE.md`. The repository is public. Do not publish further or share it broadly until the owner makes the repository private or explicitly approves replacing the archive with a sanitized copy. This audit did not read or reproduce profile contents and did not mutate the archive.
- MobSF/TLS CI validation checks Compose syntax only, using deliberately fake digest-shaped placeholders. It does not prove either image digest exists, that Nginx starts with the mounted cert, or that MobSF is reachable. No live endpoint or scan is claimed.

## Follow-up security hardening and privacy response — 2026-11-22
- User explicitly authorized proceeding with the remaining work and removal/sanitization of the legacy archive.
- Removed root SPIDER-Android-main.zip from both the feature branch and the default main branch. The archive was not extracted or displayed during this cleanup.
- IMPORTANT privacy caveat: deleting the file from current branch tips does not erase the blob from earlier public Git commits, forks, caches or existing clones. Repository is still confirmed public. The available GitHub connection exposes repository reads and code/branch writes but no visibility-setting or history-rewrite action. Owner should immediately change repository visibility to Private in GitHub Settings until the historical blob is purged from every reachable ref; after visibility is private, plan a coordinated history rewrite/force-push and collaborator re-clone. Do not claim the historical copy has been erased.
- Worker subprocesses now use a dedicated process group and Linux per-process resource limits: CPU time, address-space, per-file output size, open descriptors and process count. Defaults: 300 CPU seconds, 4 GiB address space per process, 256 MiB per file, 256 file descriptors and 64 processes per user. MAX_PROCESS_MEMORY_BYTES and MAX_PROCESS_FILE_BYTES are configurable.
- Added authenticated POST /v1/jobs/{job_id}/cancel to terminate the active process group; running requests return HTTP 409 on cancellation. APK output is cleaned on cancellation. Added tests for cancellation and resource-limit application.
- IMPORTANT: these are per-process guardrails, not aggregate per-job cgroup quotas. There is still no total workspace disk quota, egress isolation, disposable per-job container/VM, or broker-to-worker cancellation relay. Worker is still not safe for public exposure or untrusted production uploads.
- Worker tests were adapted to the cancellable runner. Current Tool Worker CI run 44994486020 for head 3fbc6783ddebaa8793e1be9e28aaa3aeaf780c79 was pending when this checkpoint was written; wait for all jobs and fix failures before treating the new limits/cancellation as verified.
- Android debug APK CI completed successfully on Agent Core run 44993676872; artifact universal-ai-assistant-debug-apk, 38,214,359 bytes, SHA-256 82489068584a636224657175c3eff04ea4280495758b261613f00c3429795e77, created 2026-11-22 and expires 2026-11-29. This is a CI debug artifact, not a signed release APK.
- PR #1 remains Draft and unmerged. Do not merge, deploy, publish a release APK or enable any public gateway without separate explicit approval.

## APK archive hardening — 2026-11-22
- APK container validation now rejects unsafe ZIP paths (including traversal/backslash paths), symlink entries, encrypted entries, individual entries over 512 MiB, total expanded content over 2 GiB, and compression ratios over 200:1. It still requires a root AndroidManifest.xml and the 100,000-entry ceiling.
- Added regression tests for ZIP-slip and high-compression-ratio APK payloads. Current PR head: d6d0d0da8ec376ec0d9a6ba58bad22a3a3ac538d.
- Latest current-head Tool Worker CI run: 44994729401; Agent Core run: 44994729475. Both were queued/pending at checkpoint update. Do not claim the latest worker changes pass until these exact runs complete.
- The previous Tool Worker run 44994486020 and several intermediate runs were cancelled by same-branch concurrency after newer commits; they are not test failures, but they do not verify the latest code.

## Future roadmap — video editing integration + dedicated AI agent (user requested, NOT STARTED)
- User wants a future video-editing capability integrated into Universal AI Assistant. They specifically want us to evaluate a suitable Android video editor app and use safe reverse-engineering/feature analysis to understand its capabilities, then add a dedicated new AI agent for video editing. User explicitly said this is for later; do not start implementation until they ask.
- Intended coverage: gaming gameplay edits (Mobile Legends clips/highlights, kills, montage, transitions, beat sync, speed ramps, overlays, captions, thumbnails), audio quality improvement (noise removal, voice clarity/enhancement, EQ, loudness normalization, music/voice mixing, ducking and sync), plus general-purpose editing for short/long videos, social formats, titles, effects, color correction, multi-track timeline and high-quality export.
- Candidate apps to evaluate at implementation time: VN Video Editor (strong free-first multitrack/keyframe baseline; Play listing advertises 4K/60fps, captions, voice-over, beat sync, speed curves and AI tools); CapCut (broad creator/gaming/social feature set, multi-track, keyframes, chroma key, captions, audio and effects; plan/region restrictions can vary); PowerDirector (traditional editor plus AI-assisted features); KineMaster (layers, chroma key, keyframes and audio controls); LumaFusion (deeper traditional timeline and multi-track audio, but paid and less AI-centric). Current reference search: Android editor comparison dated 2026-09-25 and Google Play VN listing; re-check current availability, features, price, region restrictions and Redmi 13C performance before choosing.
- Preliminary direction, not a final decision: compare VN, CapCut and PowerDirector hands-on first; choose based on feature breadth, audio tools, free-tier practicality, export quality, Android compatibility and stable workflows. Do not assume paid/premium features are available to the user. Avoid copying proprietary source code/assets, bypassing subscriptions/DRM, or reproducing protected UI; use public app behavior/docs for compatibility and build original integrations/features.
- Dedicated AI agent: add a distinct Video Editing specialist agent (working name 'Frame' or 'Cut'; final name later). It should understand editing briefs, gaming highlight selection, shot/beat timing, timeline/clip plans, audio cleanup/mixing, captions, thumbnail/storyboard prompts, export presets and quality checks. It must orchestrate only supported editor integrations or the app's own lawful editing engine; it must not claim to render/edit media unless an actual connected tool/engine performs the work.
- Architecture idea for later: separate video workspace/project model, media import permissions, non-destructive timeline/EDL, render queue, FFmpeg or supported native media engine, preview/proxy workflow, export/share, storage cleanup and explicit user approval before overwriting/deleting source media. Test low-memory/thermal performance on the user's Redmi 13C before promising 4K or heavy effects.
- Trigger phrase: when user says 'ভিডিও এডিটিং AI কাজ শুরু করো' or asks to continue this roadmap, first inspect the then-current repository and evaluate the current editor candidates; present/record the selected app and architecture before implementation. No video-editor app has been installed or integrated, and no new AI agent has been added yet.

## Agent identity, playbook and tool-map milestone — 2026-11-22
- User changed the GitHub repository visibility to Private. GitHub repository metadata and the PR workflow payload confirm `private: true` / `visibility: private`.
- Added `packages/agent-core/src/agent-playbooks.ts` with explicit role objectives, responsibilities, non-negotiable boundaries, provider preference order and least-privilege typed tool-operation mappings for all nine registered agents: Mira, Scout, Echo, Verity, Atlas, Pixel, Forge, Sentinel and Skeptic.
- Added a safe system-prompt builder and a consistency validator that checks every registered agent has a matching playbook and that mapped operations are present in the shared capability allowlist.
- Exported the playbooks from agent-core; added regression tests covering all nine IDs, role instructions, security boundaries and operation permissions.
- Added `docs/AGENT_OPERATING_MODEL.md` describing each agent, current tool/API readiness, server-side integration sequence, `Admin/` behavior and the separately planned owner-only unlock flow.
- Updated the mobile Team screen to display every agent's ID, role, responsibilities, recommended tool catalog, allowed worker operations, provider preference and explicit NOT CONNECTED runner status.
- Important status: these are now source-defined operating instructions and planning permissions, not live independent AI sessions. Gemini, Qwen, Groq and OpenRouter are provider IDs/preferences only; no live provider adapters, API credentials, signed-session gateway or server runner are connected. Scout/Verity web search and YouTube integrations are not wired. Tool catalog entries are not proof of installed/available executables.
- `Admin/` remains an urgent-priority prefix routed to Atlas; it is not authentication or permission. A separate future owner-only unlock was requested: private special letter/code + email OTP + explicit admin approval, enforced server-side. Login/registration remain paused; no secret phrase or OTP is implemented in the APK.
- CI root-cause fixes made during this pass:
  - Fixed malformed Python indentation in APK ZIP validation.
  - Fixed a malformed context-manager continuation in the cancellation test.
  - Updated security-scan and APKTool tests to mock the new bounded `_run_limited` process runner rather than the obsolete `subprocess.run` path.
- Latest code commit before this documentation-only checkpoint: `3e590ce7097b83f66b32fa572f07d1264b54d0f0`.
- Latest observed CI for that code commit: Agent Core run `44996945575` (unit tests successful; mobile typecheck in progress at last poll); Tool Worker run `44996945515` (broker tests, MobSF compose validation and reverse-engineering image passed; worker tests, Android SDK and security-scanner image still in progress at last poll). Do not claim full CI green until both runs finish successfully.
- Current feature branch remains `work/universal-ai-assistant-foundation`; Draft PR #1 remains open and unmerged. Main branch was not changed. Do not merge, deploy, publish a release APK or enable a public gateway without separate explicit approval.


## Agent API gateway + workspace integration milestone — 2026-11-22

- Confirmed repository visibility is Private.
- Added root npm workspace configuration at `package.json`; added `packages/agent-core/package.json` and package `tsconfig.json`. The mobile app now declares `@uaa/agent-core` as a workspace dependency and imports its exported package entry points. Metro is configured to resolve the shared package and root/app node_modules.
- Removed the duplicate React Native + Expo StatusBar rendering. No unused `.map(([name, role, skills], index)` pattern exists in the current App.tsx; Team data is registry-driven. App icon/splash remain intentionally deferred to the visual-branding/release phase.
- Moved all nine agent playbooks into one canonical `packages/agent-core/agent-playbooks.json`, consumed by TypeScript and the Python gateway. The mobile Team screen reads from the shared registry rather than maintaining a second hardcoded agent list.
- Cloud review note #3 was already resolved in `orchestrator.ts`: dependency cycles are rejected and `requireIndependentReview` is enforced; independent reviewer identity cannot match an assignee. Existing regression tests cover these behaviors.
- Added `backend/agent_gateway`: authenticated private-development FastAPI gateway, server-injected agent system prompts, bounded user/assistant input, provider routing, transient-only fallback, sanitized errors, provider readiness metadata and server-only credentials.
- Provider adapters in source:
  - Gemini Interactions API, using `/v1beta/interactions`, stateless `store:false`, and server-injected `system_instruction`.
  - Qwen OpenAI-compatible Chat Completions with a workspace-specific HTTPS Model Studio endpoint and same-region key.
  - Groq OpenAI-compatible Chat Completions.
  - OpenRouter Chat Completions.
- Added `gateway-client.ts` and `gateway-runner.ts`: signed-session client contract, remote task delegation to the assigned specialist, and optional independent Skeptic review. The reviewer result is parsed strictly and fails closed if invalid.
- Agent prompts now include recommended tool catalog and each agent's allowed typed worker operations. They explicitly state that tool dispatch is not yet connected; no agent may pretend a tool ran.
- Added Python gateway tests for auth, no-key fail-closed behavior, nine-agent directory, tool awareness, Qwen endpoint allowlisting, Gemini Interactions request format, Qwen request format, Groq/OpenRouter fixed endpoints, transient fallback and mocked provider responses. Added TypeScript tests for gateway session handling and remote orchestration/review.
- Important live-connection blockers: no provider API keys have been supplied/configured, no private gateway host has been deployed, no signed per-user session issuer/workspace ACL has been connected, and the mobile app does not yet call the gateway. The shared `UAA_GATEWAY_TOKEN` is strictly for private development/testing; never embed it in the APK. Real provider calls have not been made.
- Worker tool execution remains disconnected from the gateway. The worker and broker are still separate foundations; disposable per-job isolation, secure identity, upload/ACL, tool dispatch, cancellation relay and audit/result persistence must be completed before agents can run JADX/APKTool/Semgrep/Gitleaks/Trivy or other tools. Scout/Verity web/YouTube connectors are also not wired.
- Cloud review notes:
  1. Root npm workspace + agent-core package manifests/config now added.
  2. App reads registry data; canonical shared playbook JSON is used by mobile and backend.
  3. Already fixed before this pass: cycles rejected; independent review flag enforced.
  4. Duplicate StatusBar removed; no unused tuple-destructuring index pattern found.
  5. Icon/splash deferred until branding/release phase.
  6. Earlier Phase 0 install/typecheck/Android debug build had passed CI; current workspace/package/gateway changes are being revalidated.
- Latest observed current-head CI for `79cabcbfe10da9ddfb7ee85c856ac4e8927047a6`: Agent Core run `44999041035` remained pending; Tool Worker run `44999041043` was in progress with broker tests and MobSF compose validation passed, worker tests and image builds still running. Do not mark current-head CI green until both workflows finish successfully.
- `Admin/` remains urgent-priority routing to Atlas, not authentication. The separate owner-only special-letter + email OTP + approval flow remains planned but unimplemented; login/registration remain paused.
- Draft PR #1 remains open and unmerged. No release, deployment, public gateway, or main-branch merge was performed.


## Free-tier and latest CI correction milestone — 2026-11-22
- User confirmed they are a student and cannot pay for hosted APIs or servers. Project policy is now **free-first / zero-spend by default**; do not configure or enable paid fallback without explicit owner consent.
- Added UAA_FREE_ONLY=true as the gateway default. In this mode only the currently documented Gemini free-tier model gemini-3.8-flash is eligible; Qwen, Groq, OpenRouter and other Gemini model IDs are blocked even if keys are present. If free quota is exhausted, gateway fails closed instead of falling back to a potentially billable provider. Strict zero-spend setup must keep provider billing disabled. Provider free-tier terms/quotas can change.
- Added tests for the default free-only policy and for explicit paid-provider opt-out. Adapter/fallback tests explicitly opt out only inside isolated test fixtures.
- Investigated Agent Core run 44999041035: mobile TypeScript typecheck passed, but Expo export failed because the package entry point could not be resolved. Added apps/mobile/index.js using registerRootComponent and changed mobile package main to index.js.
- The same run showed 49/50 Agent Core tests passing. The single failure was an assertion expecting the exact phrase “Independent review” while the prompt said “Independently review”. Corrected the prompt wording to match the explicit test contract.
- Tool Worker run 44999041043 completed successfully across all six jobs: Android SDK image, MobSF compose syntax validation, broker tests, worker tests/base worker image, security scanner image, and reverse-engineering image. MobSF result is compose validation only, not a live MobSF scan.
- Agent Core gateway Python tests passed, including Docker image build and /health smoke test without provider credentials. Current code after the fixes still needs a fresh CI run; no current-head green result is claimed yet.
- GitHub commits containing these fixes: 108337c (review prompt), 86e17ec + bff7177 (Expo entry point), bde680a / ada834f / a2176ce / 5d32174 / 8c67dcb (free-tier guard, docs and tests).
- Current free hosting candidates researched: Cloudflare Workers free tier is suitable for lightweight edge API work but has strict per-request CPU limits; Render offers free FastAPI test hosting that sleeps after 15 idle minutes and may restart; Cloudflare Containers have included usage allowances but need careful quota/billing configuration. Hosting choice remains uncommitted until an account/secret setup can be performed without paid activation.
- No paid services were enabled, no billing account was created, no provider API calls were made, and no credentials were requested in chat. Draft PR #1 remains unmerged; no public deployment or release.

## Signed workspace session foundation — 2026-11-22
- Replaced production-default shared bearer-token authentication with HS256 signed session JWT validation in `backend/agent_gateway/session_auth.py`.
- Required claims: issuer, audience, subject, workspace ID, session ID, issued-at and expiry; optional not-before; maximum token lifetime one hour; validates signature with constant-time comparison and rejects malformed/expired/future/overlong sessions.
- Gateway protected routes now require a verified session by default. Legacy `UAA_GATEWAY_TOKEN` compatibility is disabled unless `UAA_ALLOW_LEGACY_GATEWAY_TOKEN=true` is explicitly set for isolated local development.
- Added regression tests for valid signed sessions, disabled legacy-token mode, wrong audience and expired sessions.
- Updated `.env.example` and gateway README with the trusted identity-issuer contract. No identity issuer, login UI, OTP, workspace data ACL enforcement, owner-only admin unlock, rate limiting, usage budget or request audit middleware is implemented yet. The verifier returns a principal but does not itself create accounts or mint tokens.
- Free-only provider policy remains enabled by default; no paid fallback, API key or hosting service was configured.
- Current code commit for session verifier/tests: `9784dcfe56a11c09384abdb7742a743d2b276734`; environment/docs commits followed, with latest observed branch commit `5268ea0fad60671bbdbccfd6155954850691ee27`.
- Fresh CI runs for the updated branch head: Agent Core `45000661294` and Tool Worker `45000661297` were pending at checkpoint update. Earlier Tool Worker run `44999994928` passed all six jobs; earlier Agent Core run `44999994948` had gateway tests and unit tests pass while mobile typecheck/export/debug APK job was still running, then was superseded/cancelled by newer commits. Do not claim the current session-auth tests or APK build passed until current-head CI completes.
- Draft PR #1 remains open; main remains unchanged. No deployment, release APK publication or merge.
- Next safe work: wait for current-head CI; inspect and fix any failures; then add authenticated workspace-scoped job/artifact APIs and audit context before mobile gateway integration. Do not expose worker operations until disposable sandbox resource/egress limits and server-side approval enforcement are implemented.

## Single-owner unlock + private GitHub build bridge — 2026-11-22
- User clarified the app is private and single-owner only. Remove any public registration, multi-user accounts, email login or generic user/workspace selection from the product plan. The owner types `Admin/ <private-command>`; the prefix routes the special command, while the suffix is checked only by the private backend. Do not write the plaintext command into source, APK, local storage, chat history, logs or documentation.
- Added Argon2id verification for `UAA_ADMIN_UNLOCK_HASH` in the private gateway. On success it issues a short-lived (max 1 hour) HS256 JWT with fixed principal `sub=owner`, `workspace_id=personal`, `role=owner`. The verifier now rejects any non-owner principal. No identity provider, account database, email OTP or user registration is required.
- Added per-process 5-attempt/15-minute unlock throttle. Production must additionally enforce edge rate limiting because multiple processes do not share the in-memory throttle.
- Mobile Admin screen now accepts the `Admin/` prefix + command using secure text input, sends the command once over HTTPS, clears it on success, and holds only the issued session token in React state. Neither the command nor token is persisted in AsyncStorage; app restart requires a new unlock. The owner-session UI is a gateway session indicator only; privileged destructive actions are not yet wired.
- Added `gateway-client.ts` unlock helper and tests. An initial CI run found a malformed slash-normalization regex; it was fixed in commit `320526b787210921406e30c10f41ce49df224bcd`. The next CI run showed the expected superseded/cancelled jobs; fresh latest-head CI is still required.
- Added `backend/agent_gateway/github_bridge.py`: fixed private repository and feature-branch scope, text-only file read/write, path traversal and hidden/secret path denial, blocked binary/signing files, basic credential-pattern write rejection, 512 KB source file limit, fixed Actions workflow dispatch and build status inspection. The bridge cannot write to main or choose arbitrary repositories, branches, workflows, URLs or shell commands.
- Added owner-authenticated routes for GitHub status/tree/file read/write and Android debug APK build dispatch. Added mobile controls to check GitHub connection and request a debug APK build after owner unlock.
- GitHub access for the APK is separate from ChatGPT's GitHub connector. The app-side bridge requires a server-only `UAA_GITHUB_TOKEN` (prefer a GitHub App installation token; fine-grained PAT is an alternative) with only this private repository's Contents read/write and Actions read/write permissions. No token has been configured or committed; until configured, app GitHub bridge will return not-configured. The ChatGPT GitHub connector itself can continue editing this repository in this chat.
- Updated gateway Docker image to copy both `session_auth.py` and `github_bridge.py`; added Argon2id dependency and environment documentation. No hosting/deployment or external GitHub credential setup has been performed.
- Added tests for owner unlock, token expiry/claims, rate limit, GitHub path allowlist, secret-write blocking, fixed feature branch and fixed workflow dispatch. CI for latest branch changes must be checked; do not claim these new tests or a fresh APK build pass until Actions completes.
- Current active branch remains `work/universal-ai-assistant-foundation`; Draft PR #1 remains open and unmerged; main remains unchanged. No release APK or production deployment.
- Next sequence: verify current Agent Core + Tool Worker CI; fix failures; add GitHub tree/file/build status UI feedback and wire agents through the fixed GitHub bridge; then connect worker broker operations under the same owner session with disposable sandbox/approval enforcement. Do not make the bridge expose arbitrary shell execution.

## GitHub API app integration follow-up — 2026-11-22
- Expanded the owner-authenticated mobile gateway client with GitHub bridge status, debug APK dispatch and latest build/artifact status.
- Tools tab now includes owner-only actions: check private GitHub bridge, request Android debug APK build, and inspect the latest build result/artifact metadata. Requires the owner unlock token in memory and the server-side GitHub credential.
- Added `GET /v1/github/builds/latest` and typed client result.
- Hardened GitHub bridge path filtering in tree responses and write requests; added obvious private-key/GitHub token/Google API key/configured secret pattern detection to block credential-like source writes.
- Added regression tests for hidden/secret path denial, credential-write blocking, latest build empty state and fixed branch/workflow dispatch.
- Fixed gateway container to copy `session_auth.py` and `github_bridge.py`; added Argon2id dependency. No deployment, GitHub token or provider credential has been configured.
- Current latest code commit before this checkpoint update: `6fc39a42951be6e1ee9de9f858adb2a1b7de4013`; latest docs commit `48082e9b6d983aa2e22131d87edb28b3e7a8d615`. The GitHub bridge implementation commits include `775e2ed`, `961d7da`, `3316cc6`, `f37c63a`, `03005b4`, `4cf6df7`, `aca9e46`, and `6fc39a4`.
- Earlier Agent Core CI run `45001663019` was superseded/cancelled after a unit-test failure caused by an invalid slash regex in the new mobile unlock client. This was fixed in `320526b`; the later unit-test job on run `45001568161` passed, while its other jobs were superseded.
- Current PR run for code commit `6fc39a4`: Agent Core `45001670855` still in progress at last poll; Tool Worker `45001670846` was cancelled by a newer commit. Latest current-head run for docs commit `48082e9`: Agent Core `45001693094` queued/in progress and Tool Worker `45001693065` in progress, with MobSF compose validation successful and remaining image/tests still running. These are not full green checks.
- PR #1 remains Draft, open and unmerged; main unchanged. Repository visibility is Private. No APK from the new code has been built/verified yet.
- Next: inspect current-head Agent Core gateway/unit/typecheck/APK results and Tool Worker results; fix any failure; then add agent-facing GitHub read/write/build operations through the restricted typed bridge and only afterward connect the worker job broker. Do not put a GitHub token, unlock phrase, signing secret or provider key in app source.

## Latest GitHub bridge CI correction — 2026-11-22
- Agent Core run `45001693094` exposed one path-policy regression: `credentials.json` was not blocked because the first implementation compared exact path components. Updated path validation to block any component containing `credential` or `secret`; commit `1a29a91cfafaec09a02380e153ddf01747a9599d`.
- On that corrected commit, Agent Core gateway tests passed and unit tests passed. Mobile typecheck was superseded/cancelled by later commits; no current-head APK build success is claimed.
- Current branch head is `99647d526074200f8683880fdd223999caf0f223` (mobile parser accepts `Admin/@unlock-command` and `Admin/ @unlock-command`).
- Latest current-head Agent Core run `45001819032` is queued; Tool Worker run `45001818943` is pending. Earlier Tool Worker run `45001759921` has broker tests and MobSF compose validation passing while image and worker tests remain in progress. Wait for latest-head CI before claiming all checks green.
- No app gateway URL, GitHub token, Argon2id hash, signing secret or AI provider key has been configured. The new APK UI is source code only until the private gateway is deployed and build variables/secrets are configured.


## Provider quota reset visibility — 2026-11-22
- Added provider-specific rate-limit metadata extraction for HTTP 429 responses from Gemini, Qwen, Groq and OpenRouter adapters.
- Reset time is parsed only from provider response metadata: `Retry-After` (seconds or HTTP date), `X-RateLimit-Reset` (Unix timestamp), or Google-style `retryDelay` details. The gateway does not invent a reset time when the provider omits it.
- Added owner-authenticated `GET /v1/providers/limits` endpoint. It reports active in-process provider cooldowns and removes entries only after a known reset time has passed or a later successful request clears that provider's limit.
- Mobile Home now has an AI Provider Quota / Reset Tracker with a manual status refresh. Exact reset timestamps are rendered in `Asia/Dhaka` (Bangladesh time); if no reliable provider reset metadata exists, the UI explicitly says the exact time is unknown. The last provider report is cached locally in AsyncStorage (no credentials or session tokens are stored) so it remains visible after app restart; expired expected reset times are labelled as elapsed, not as a guarantee that service is available.
- Added gateway unit tests for numeric Retry-After, Unix reset timestamps, unknown reset values and owner-authenticated status access; added mobile gateway-client contract test.
- Follow-up fix corrected decimal retry-delay parsing.
- Commits for this milestone: `2e6d4e5` (gateway metadata/status API), `dff9699` (typed client), `42bd479` (gateway tests), `7328ec4` (client test), `c799287` (mobile UI), `6241f90` (retry-delay parser fix).
- Important limitations: authoritative quota status is currently held in gateway process memory and will be lost if the gateway restarts or is redeployed; durable server-side database storage and automatic background refresh are not implemented. The phone caches the last report locally, and the owner can manually refresh it. The mobile UI does not yet initiate live agent requests; the gateway API is the component that records a provider 429 when a live request reaches it. The mobile UI does not yet initiate live agent requests; the gateway API is the component that records a provider 429 when a live request reaches it.
- No provider API keys, gateway deployment, paid provider, or live provider request has been configured or performed. Free-only policy remains unchanged.
- Current feature branch remains `work/universal-ai-assistant-foundation`; Draft PR #1 remains unmerged. Latest code commit at this checkpoint update: `6241f909e7f46887113929378f3ca5669b5862e3`. GitHub connector did not report any PR-triggered workflow runs for this commit at the time of checking; CI is therefore **not verified** for this milestone.

- Follow-up hardening: added parsing for `Retry-After-Ms`, ISO or epoch `X-RateLimit-Reset`, and provider-specific request/token reset duration headers; added tests for Google-style decimal `retryDelay` and Groq-style reset durations. Fixed a cache initialization race so the app does not delete a saved quota report before loading it.
- Latest code commits after the first tracker pass: `8aa62e7` (provider-specific header parsing), `70b17e6` (parser tests), `64a5a5f` (local quota report cache), `8968c15` (duration regex correction), `09072db` (cache load/delete race fix).


## Quota tracker CI status — 2026-11-22
- Agent Core workflow run `45002647655` for quota-tracker code completed the following successfully: agent-core unit tests, gateway security/provider tests (including new reset parsing/status endpoint tests), gateway Docker image build, gateway `/health` smoke test, mobile TypeScript typecheck, Android JS bundle export, and Expo Android native prebuild.
- The final `assembleDebug` step was still in progress at the last poll; no APK artifact is claimed yet.
- Tool Worker workflow run `45002647658` was still pending with no jobs reported at the last poll. Its result is not verified.
- A previous Agent Core attempt for the intermediate commit was cancelled by newer commits; use the later run above as the current verification.
- Branch remains separate from main; Draft PR #1 remains open and unmerged. Do not merge or release based on partial checks.


## Passwordless owner passkey authentication — 2026-11-22
- Preserved the existing `Admin/ @unlock/chat` owner command as a recovery/fallback method; it remains server-hash verified and is never stored in the APK or local app storage.
- Added `backend/agent_gateway/passkey_auth.py` using pinned `webauthn==2.2.0`: WebAuthn registration and assertion verification, required user verification, 5-minute single-use challenges, persistent SQLite credential records, sign-counter updates, and a maximum of five owner passkeys.
- Added owner-authenticated enrollment/status routes and passwordless authentication routes. Enrollment requires a current signed owner session; unauthenticated clients cannot enroll. Passkey authentication issues the same short-lived owner JWT only after server-side signature, challenge, RP ID, origin and user-verification checks succeed.
- Added `react-native-passkeys@0.4.2` to the Expo app and typed client methods for native Credential Manager passkey registration/login. Admin UI now offers passkey unlock and registration while retaining the original command.
- Credential records are stored only in the gateway SQLite database at `UAA_AUTH_DB_PATH` (default `/data/uaa-auth.sqlite3`); Docker image creates this directory, but deployment must mount a persistent private volume.
- Android origin validation accepts only the exact `android:apk-key-hash:<base64url SHA-256 signing fingerprint>` format; web origins must be HTTPS and match the configured RP domain. Android `assetlinks.json` must be hosted at the RP domain.
- Passkey feature is fail-closed and **not active yet** until a stable HTTPS gateway/RP domain is selected, `UAA_PASSKEY_RP_ID` / `UAA_PASSKEY_ORIGIN` are configured, Android `.well-known/assetlinks.json` is hosted with the final APK signing SHA-256 fingerprint and the app is rebuilt. No guessed domain or signing fingerprint was inserted.
- No email/SMS OTP, public registration, user accounts, or typed second password added. Existing owner command remains available as recovery.
- CI tests added for signed-session-only enrollment, missing-domain fail-closed behavior, origin allowlisting and single-use challenge consumption. Run fresh Agent Core and Tool Worker workflows and inspect Android APK build after these code changes before claiming success.
- External implementation references: Expo's passkey integration and native build requirements; Google Android Credential Manager / WebAuthn origin guidance; `react-native-passkeys` 0.4.2 setup and API.


## Latest passkey and repository verification — 2026-11-22
- Follow-up hardening: Android passkey origin is checked against the exact `android:apk-key-hash:<base64url SHA-256 signing certificate>` format; HTTPS origins must match the configured RP domain. Malformed ports fail closed.
- Passkey SQLite directory/file permissions are restricted (new directory mode 0700; database file mode 0600). Docker creates and assigns `/data` to the gateway user. The deployment still must mount persistent storage there.
- Added per-process passkey login throttling (10 requests / 15 minutes); production hosting must also enforce shared edge rate limiting.
- Added `docs/PASSKEY_SETUP.md` with exact Android Asset Links, final signing fingerprint, RP ID/origin and enrollment steps. No real hostname or fingerprint has been guessed.
- Added native `react-native-passkeys@0.4.2` dependency and mobile UI/client methods. Native module is dynamically imported only when passkey actions are used so Node-based agent-core tests do not load Android native code.
- Current code commits include passkey backend, Docker data directory, native client/UI, tests, workflow push triggers, Android origin validation, throttling and setup guide. Latest known commit at checkpoint: `78278d38a8f4bab112d0ab3987ccec231d47fe12`.
- Current-head CI is **not verified**: the GitHub connector's current commit status response is empty and its commit-workflow wrapper did not return a run for the latest commit. Earlier run `45002647655` passed gateway tests, unit tests, typecheck, JS export and native prebuild before the passkey additions; its Android assembleDebug was still in progress at the last poll. Do not treat that earlier run as validation of passkey code.
- Branch comparison against `main` reports `diverged`, 470 commits ahead and 5 behind. Do not merge PR #1 or rebase automatically; inspect the divergence carefully before any merge.
- PR #1 remains Draft/open/unmerged; main unchanged.
- Remaining activation requirements: stable HTTPS gateway/RP domain, correct Android Asset Links for the final APK signing cert, private persistent `/data` volume, server-side environment settings, real passkey enrollment on Redmi 13C and a full app-restart login test.
- AI-to-GitHub autonomous tool calling and owner-approved write/build queue are still **not implemented**. The fixed-repository GitHub bridge can be called by the authenticated app, but the agents' provider gateway still explicitly says tool dispatch is not connected. Next engineering phase: implement a typed GitHub proposal queue with preview + explicit owner approval, then wire a bounded agent tool-call loop; never give agents arbitrary shell, repository, branch or workflow access.


## Follow-up passkey hardening — 2026-11-22
- Hardened WebAuthn Base64URL decoding: reject invalid characters and impossible encoded lengths instead of permissive decoding.
- Added a SQLite database trigger enforcing the maximum of five owner passkeys even if a future code path forgets the application-level check.
- Serialized the enrollment count-and-insert sequence with BEGIN IMMEDIATE, preventing concurrent registration requests from exceeding the five-credential cap.
- Added regression tests for the database-level five-passkey limit and malformed Base64URL values.
- Commits: b5daf380e10bad96310fa187d5b051ec83989f13 (backend hardening) and ce568a584857d94ccbfbcce2892487d3fdb6c135 (tests).
- Current combined commit status is empty and the GitHub connector's commit-run lookup only returns PR-triggered runs; it returned no run for the latest push commit. Therefore the new tests and current-head APK are NOT verified. Do not infer success from older CI.
- Branch comparison currently reports 472 commits ahead and 5 behind main. The feature branch is still isolated; do not merge/rebase automatically.
- Next: obtain an Actions run/job result for this exact commit; implement a persistent GitHub change-proposal/owner-approval queue before allowing agents to write; then connect a bounded provider tool-call dispatcher and the worker broker.


## Owner-approved GitHub proposal workflow — 2026-11-22
- Added backend module backend/agent_gateway/github_proposals.py with a private SQLite proposal store, 24-hour expiry, content SHA-256, base GitHub blob SHA, and states for pending/approving/approved/rejected/expired/conflict/failed.
- Existing PUT /v1/github/file no longer commits directly: it creates a pending proposal. Owner-only endpoints list, preview, approve and reject proposals.
- All GitHub control routes now require the signed single-owner session; the optional legacy shared development token is insufficient for these privileged actions.
- Approval is explicit in the mobile Tools tab: refresh queue, preview complete text, approve or reject. Rejection makes no GitHub change.
- Approval re-checks the original file blob SHA and the GitHub write function also checks expected SHA before issuing the content API write, preventing stale proposals from overwriting newer source.
- Added proposal database path to gateway environment example and copied the proposal module into the gateway Docker image.
- Added backend tests for proposal create/approve/reject, secret/path rejection, stale-file conflict, owner-session route enforcement, and typed client proposal/approval flow. Added a stale-SHA write regression test.
- Client functions are typed and mobile UI now exposes the owner review queue. The AI model provider tool-calling dispatcher is NOT yet connected, so agents cannot independently create proposals from their model output yet; the queue is ready for that next integration.
- Latest known code commit before the roadmap update: e41a6bdb7bccba0ae8dab223f809c69655e6bd91. Roadmap documentation commit: 678906a821fcdac07eabe5c0341de4334042a3a4.
- GitHub Actions runs appeared for the latest code commit: Agent Core run 45005625248 and Tool Worker run 45005625292. Both were pending with no jobs returned at the last poll. Their results are not verified; the current APK is not confirmed built.
- Current branch comparison: 494 commits ahead and 5 behind main at the last comparison. Do not merge/rebase automatically. Draft PR #1 remains open.
- Manual activation still requires private gateway hosting/domain, owner hash and session-signing secret, GitHub token, persistent /data volume, and final Android signing fingerprint + assetlinks.json. Do not put any secrets in chat or the APK.


## CI root-cause fix and rerun — 2026-11-22
- Current PR head before this checkpoint: 6902e7aaecd39f73871481cf5e30597ccf0d0655.
- Run 45005793012 exposed one exact syntax defect: an extra backslash in publicGatewayEndpoint URL trimming at gateway-client.ts line 198. This caused both the agent-core gateway-client/gateway-runner test files and mobile TypeScript check to fail at parse time; gateway Python tests passed.
- Corrected the malformed regex to the same valid slash-trimming pattern used by the other gateway URL helpers. Commit: 6902e7aaecd39f73871481cf5e30597ccf0d0655.
- Fresh Agent Core run 45005867510: unit-tests COMPLETED SUCCESS; mobile-typecheck and gateway-tests were still IN PROGRESS at last poll. This workflow also runs Android export, native prebuild and assembleDebug within the mobile job; no APK success is confirmed yet.
- Tool Worker run 45005867534 was PENDING with no job list returned at last poll.
- Do not merge or release until all latest-head jobs finish and the APK artifact is confirmed.


## Owner authentication and domain preference — 2026-11-22
- User created DuckDNS label `merajuaa`; expected hostname is `merajuaa.duckdns.org` if created on DuckDNS. Exact hostname and DNS resolution still need confirmation. Never request or store the DuckDNS token in chat.
- User's Redmi 13C / Android 15 already has fingerprint and pattern lock enabled.
- User explicitly prefers Android system device authentication over WebAuthn passkeys and does not want Android signing fingerprints or Digital Asset Links.
- Added `docs/ANDROID_DEVICE_LOCK_AUTH.md` defining migration: Android BiometricPrompt with `BIOMETRIC_STRONG | DEVICE_CREDENTIAL`, non-exportable per-use Android Keystore EC key, single-use backend challenges and server-side signature verification. Device PIN/pattern/biometrics must never be sent to the app server.
- Marked `docs/PASSKEY_SETUP.md` deprecated and updated README not to activate WebAuthn or request signing fingerprints.
- This is documentation/product decision only. Old WebAuthn source, dependency and UI remain temporarily; replacement native Android module and backend device-key endpoints are NOT implemented. Do not claim device-lock login is ready.
- Hosting research: Render free Docker services sleep after 15 minutes, have ephemeral filesystems, and its free Postgres expires after 30 days; not suitable for current SQLite `/data` state without architectural changes. Northflank advertises a $20 Sandbox allowance but its docs say a payment method is required to create resources. Supabase Free Postgres has a 500 MB limit and pauses after one week inactive; integration requires a database adapter/migration and backup strategy.
- Latest documentation commits: `7cc996252ebf86bf31c34b68fcf65db24b2d4a24`, `f26a88c9ee5e7a0e6367548db179596f9437fe63`, `c4ee6cd35ab42cff21b13a194ac1e05fc8fd8ff2`.
- Next: implement/test native Android Keystore + BiometricPrompt module; implement persistent challenge/device registration/revocation and signature verification in gateway; replace mobile passkey UI with device-lock enrollment/unlock; remove WebAuthn dependency/source only after Redmi 13C end-to-end verification; then choose hosting and durable database architecture.


## Cross-chat resume and 22-work-item execution board — 2026-11-22

### User's standing instructions
- Continue the Universal AI Assistant (UAA) project autonomously, one task at a time, without repeatedly waiting for the user or asking unnecessary questions.
- Save project decisions, current progress, blockers and exact next steps here so a new chat tab can resume without the user re-explaining.
- UAA is a private single-owner app, separate from SPIDER. Keep the nine agents and their existing names/roles, preserve `Admin/`, keep the free-first policy, and do not add public registration, email/SMS OTP, or multi-user accounts.
- Do not merge PR #1 or change `main` without explicit user approval. Keep work on `work/universal-ai-assistant-foundation`.
- User's Redmi 13C runs Android 15 and already has fingerprint and pattern lock enabled. User does not want WebAuthn signing fingerprints or Digital Asset Links.
- User supplied DuckDNS label `merajuaa`; if created on DuckDNS, expected hostname is `merajuaa.duckdns.org`. Exact FQDN/DNS resolution has not yet been verified. Never ask for or record the DuckDNS token.
- Never ask the user to send passwords, PIN/pattern, GitHub token, domain token, API keys, private hashes or signing keys in chat.

### Current branch / PR
- Repository: `merajxxxx987-sketch/Ml` (private).
- Branch: `work/universal-ai-assistant-foundation`.
- Draft PR #1: https://github.com/merajxxxx987-sketch/Ml/pull/1
- Last verified PR head at this checkpoint: `44dd799dfedb532012f6c3c26f65e8c4c19dac08`.
- PR #1 remains Draft/open/unmerged. `main` remains unchanged.

### Device-lock authentication implementation progress
- Added `backend/agent_gateway/device_lock_auth.py`: private SQLite device registry; P-256 public-key validation; ECDSA/SHA-256 signature checks; 120-second single-use registration/authentication challenges; max five enrolled devices; device listing/revocation; persistent per-client attempt throttling.
- Added owner-protected enrollment/list/revoke routes and public passwordless challenge/verify routes in `backend/agent_gateway/app.py`.
- Added `cryptography==45.0.4`, Docker copy for the new backend module and `UAA_DEVICE_LOCK_DB_PATH=/data/uaa-device-lock.sqlite3`.
- Added backend unit tests: `tests/test_device_lock_auth.py` and `tests/test_device_lock_routes.py`; tests cover enrollment, P-256 validation, bad signatures, challenge replay, revocation, rate limiting and owner-session route protection.
- Added local Expo module `apps/mobile/modules/uaa-device-lock`: Android Keystore P-256 signing key, per-use user authentication, BiometricPrompt with `BIOMETRIC_STRONG | DEVICE_CREDENTIAL`, and device ID in app-private SharedPreferences. Private key never leaves Android.
- Added typed gateway client methods and mobile Admin UI for device enrollment/unlock. Removed passkey buttons from the mobile UI. Original owner recovery command remains.
- Updated device-lock documentation and backend README. Old WebAuthn backend source/dependency remain temporarily only for rollback; setup guide is deprecated. Do not configure RP IDs, Asset Links or signing fingerprints.
- **Not yet verified:** latest CI for the device-lock implementation, Android native module compilation, APK artifact, and physical fingerprint/pattern fallback on the Redmi 13C. Do not call this production-ready until those checks pass.

### 22-item remaining-work board (constructed from the existing roadmap; statuses must be updated as evidence arrives)
1. **Current-head CI and APK build** — IN PROGRESS. Check Agent Core run `45008986297`; Tool Worker run `45008986292`. Prior Agent Core run `45008026526` passed unit tests, gateway tests, mobile typecheck, Android JS export and Expo prebuild; APK assemble was still running then, so no artifact was confirmed from it.
2. **Native Android device-lock integration** — SOURCE IMPLEMENTED; mobile typecheck, Android JS export and Expo native prebuild passed in run 45009714061; Gradle assembleDebug was still running at last poll. Redmi 13C tests pending.
3. **Backend device-lock enrollment/authentication** — SOURCE IMPLEMENTED; gateway regression tests and gateway Docker build passed in run 45009714061 after fixing a syntax defect. Recheck latest run after session registry and worker bridge changes.
4. **Retire old WebAuthn passkey code/dependency** — BLOCKED until device-lock APK passes physical-device enrollment, fingerprint, pattern fallback and restart tests.
5. **Owner session lifecycle and abuse protection** — SOURCE IMPLEMENTED/PARTIAL. One-hour owner JWTs are registered in a private persistent SQLite session registry; every protected request checks exact jti/iat/exp and rejects unknown/revoked sessions; logout revokes the token server-side. Session-store and logout regression tests passed in Agent Core run 45009714061. Recovery unlock still has a per-process throttle; trusted-edge shared rate limiting remains.
6. **Confirm DuckDNS hostname and HTTPS DNS** — WAITING FOR DNS CHECK. User supplied label `merajuaa`; do not request the DuckDNS secret/token.
7. **Select genuinely free HTTPS hosting** — NOT STARTED. Reject ephemeral storage for SQLite; verify payment-card requirements and inactivity/sleep limits before recommending.
8. **Durable database strategy** — PARTIAL. Several services use SQLite at `/data`; production needs persistent volume or a tested Postgres adapter/migration, backup and restore.
9. **Deploy private gateway and configure server environment** — NOT STARTED. Requires HTTPS host, durable DB, owner Argon2id hash, session signing secret, free-only provider config and optional GitHub token stored only server-side.
10. **Connect mobile app to deployed gateway** — SOURCE CONTRACT EXISTS; deployment URL/build-time config and live auth test pending.
11. **Run real AI provider requests under free-only policy** — NOT STARTED. `UAA_FREE_ONLY=true` remains default; no keys configured and no live provider execution verified.
12. **Implement bounded AI model tool-calling dispatcher** — NOT STARTED. Agents currently cannot invoke tools from model tool calls.
13. **Connect agent tool calls to GitHub proposal queue** — PARTIAL. Proposal queue/preview/owner approval exists; model-to-proposal dispatcher is missing.
14. **Connect gateway to worker and job broker** — PARTIAL. Typed worker, SQLite broker, lease and artifact primitives exist; authenticated dispatch/result callback and app-facing job API are missing.
15. **Implement disposable worker sandbox limits** — NOT STARTED. Enforce CPU/RAM/PID/time/disk/egress and no host secrets before enabling untrusted APK/source jobs.
16. **Add authenticated APK/source upload APIs** — PARTIAL. Quarantine-first artifact storage primitive exists; upload/download/delete routes and mobile flow are not connected.
17. **Add scanner attestation, retention and audit integration** — PARTIAL. Audit/retention primitives exist; trusted scan callback, approval binding, cleanup scheduler and end-to-end evidence remain.
18. **Connect and probe JADX/APKTool/MobSF and security tools** — PARTIAL. Dockerfiles/typed operations and CI image builds exist. Added authenticated server-to-server worker probe bridge, owner-only /v1/tools/probe gateway route, mobile client/UI and regression tests. No worker host is deployed, so live tool availability remains unverified.
19. **Connect Scout web search** — NOT STARTED. Must use a trusted, bounded server-side search connector and cite real sources.
20. **Connect YouTube search and Verity source verification** — NOT STARTED. No fabricated search results; connector keys remain server-side and free-tier limits respected.
21. **Remote agents, widgets, uploads, persistent chat/memory and realtime task lifecycle** — NOT STARTED/PARTIAL. Need safe pairing/invites, widget chat, persistent conversations, live task status, cancellation relay and durable audit.
22. **Full Redmi 13C end-to-end verification and release** — NOT STARTED. Test owner recovery, fingerprint, pattern fallback, app restart, gateway, AI, GitHub approval, APK inspection/build, uploads/scans and failure recovery; only then prepare a release artifact.

### Latest CI observations
- Agent Core run `45008986297` was pending/queued with no jobs returned at the last poll.
- Tool Worker run `45008986292`: at last poll jobs were in progress/queued; do not claim the run green.
- Older Tool Worker run `45008026531` completed all six jobs successfully (worker tests/base image, broker tests, Android SDK image, JADX/APKTool image, security scanner image, MobSF compose validation). This verifies CI builds, not deployment to a live worker host.
- Older Agent Core run `45008026526`: unit tests, gateway tests, mobile typecheck, Android JS export and native prebuild passed; Android `assembleDebug` was still in progress at last poll.

### Immediate next action on resume
1. Poll `45008986297` and `45008986292`; fix every failure and rerun.
2. If Kotlin/native module build fails, fix module autolinking/dependency/API compatibility before touching the next feature.
3. Once CI builds, inspect the exact APK artifact and then ask the user to install it on Redmi 13C for fingerprint and pattern fallback testing.
4. Do not remove legacy WebAuthn backend dependency until physical-device tests succeed.
5. Continue down the 22-item board, updating status and this checkpoint after each completed task.


## Owner session registry implementation — 2026-11-22
- Added `backend/agent_gateway/session_store.py`: persistent SQLite session registry, exact token ID/issued-at/expiry matching, expired-session cleanup on issuance and immediate server-side revocation.
- `session_auth.py` now registers every issued owner JWT and rejects tokens that are unknown, expired or revoked; registry failure is fail-closed with HTTP 503.
- Added owner-only `POST /v1/admin/session/logout` and typed mobile client method. Admin "LOCK OWNER CONTROLS" now attempts server-side revocation before clearing the in-memory token; if network revocation fails, UI clearly says only local lock is confirmed and JWT still expires automatically.
- Added `UAA_SESSION_DB_PATH=/data/uaa-sessions.sqlite3` to the private environment example and copied session_store.py into the gateway Docker image.
- Added session-store unit tests and gateway logout regression coverage.
- Latest code commit after test fix: `ac02121ea597d76db9ac53962f59adcdc611fabb`.
- CI run for this head: Agent Core `45009652919` and Tool Worker `45009652806` were pending at last poll; check them before claiming success.
- Previous Agent Core run `45009495020` failed because `device_lock_auth.py:list_devices()` was missing a `finally: db.close()` block, causing a Python SyntaxError and preventing gateway test imports. Fixed in `1ef14f6cd4f829af7285caca61f9341811b92923`. The same run also exposed test isolation requiring `UAA_SESSION_DB_PATH` under the owner-unlock test; added in `ac02121ea597d76db9ac53962f59adcdc611fabb`. Verify both fixes on the new CI run.
- Session registry must be mounted on durable private storage in production; ephemeral filesystem would invalidate all active sessions on restart and is not acceptable for deployment.


## Private worker probe bridge — 2026-11-22
- Added backend/agent_gateway/worker_bridge.py: validates a fixed private HTTPS worker URL from server environment, authenticates with a server-only worker token, uses strict timeout/no redirects/no proxy inheritance, bounds response size and filters tool IDs/availability/version fields.
- Added owner-authenticated GET /v1/tools/probe; mobile client and Admin/Tools UI can request a live availability report without ever receiving the worker URL or token.
- Added regression tests for HTTPS/URL validation, missing secrets, private token use, unknown tool filtering and sanitized worker auth failures; added route test requiring a signed owner session.
- Added worker bridge to gateway Docker image and .env.example; docs explain that a positive probe only means an executable exists and does not prove end-to-end job readiness.
- No private worker host or UAA_WORKER_TOKEN has been configured. The probe UI will correctly report unavailable until the worker is privately deployed.
- Latest code commit at this checkpoint: d0d9fd6e2093c6fab149a8c860a4a8c6616db7b6.
- Current Agent Core run 45010105898: unit-tests passed; gateway-tests and mobile-typecheck were still in progress at last poll. Current Tool Worker run 45010106046 was pending. Check current statuses before claiming CI success.

## Free-first hosting research — 2026-11-22
- Added docs/HOSTING_DECISION.md with the current candidate architecture: Render Free Docker web service for the stateless HTTPS gateway + Neon Free Postgres and Neon Object Storage for durable metadata/files.
- Render Free: no-card free Docker/web service is advertised, 750 workspace instance hours/month, sleeps after 15 minutes idle, has ephemeral filesystem, cannot attach persistent disks or run background workers/cron, and its own free Postgres expires after 30 days. It does support custom domains and managed TLS. See https://render.com/docs/free and https://render.com/hosting/docker.
- Neon Free: current official docs state 1 GB Postgres storage/project, 100 compute-hours/project/month, 5 GB public network transfer, 5-minute scale-to-zero; Neon Object Storage includes 5 GB/project and is S3-compatible. See https://neon.com/docs/introduction/plans and https://neon.com/blog/neon-backend-is-ga.
- This is only a candidate, not a deployment. All SQLite-backed session/device/proposal/broker/audit stores need a tested durable database adapter/migration; artifact files need private object storage; Render Free cannot run the long-lived worker service. Do not deploy the existing gateway unchanged.
- A Render-provided HTTPS hostname may be sufficient; custom DuckDNS use is optional and DNS verification remains pending. Do not ask for the DuckDNS token.


## Latest CI verification — 2026-11-22 10:04 UTC
- Latest code commit: c590cb04b75ffb4396634576e9b408f347de9e99.
- Agent Core run 45010295578: unit-tests SUCCESS; gateway-tests SUCCESS, including device-lock, session registry/revocation, worker bridge and route tests; gateway Docker image build SUCCESS; gateway liveness smoke test SUCCESS. Mobile typecheck SUCCESS; Android JS export SUCCESS; Expo native prebuild SUCCESS; Gradle assembleDebug was still running at last poll. No APK artifact is confirmed yet.
- Tool Worker run 45010295576: worker-tests SUCCESS; broker-tests SUCCESS; Android SDK image SUCCESS; JADX/APKTool image SUCCESS; security scanner image SUCCESS; MobSF compose validation SUCCESS. These are CI test/image-build results only; no live worker host is deployed.
- The previous gateway run 45010160245 failed because a test fixture JTI began with a value rejected by the original overly strict session-ID validator. Validator now accepts the base64url alphabet and production-length identifiers; test fixture is 24 characters. The latest gateway run passed.
- If resuming in another tab, first check whether run 45010295578 finished and whether it uploaded a debug APK. Then update this checkpoint before further coding.


## UAA Resume Checkpoint — 2026-11-22 20:00 Bangladesh time
- Latest feature branch head: `3df9601363d22b1c85663595b28a80078b44c297` (Draft PR #1 remains open and unmerged).
- Confirmed previous Android debug APK build at Agent Core run `45028952217`: unit-tests, mobile typecheck, JS export, Expo native generation, Gradle debug APK assembly and artifact upload all succeeded. This is a CI artifact only; it has NOT been installed or physically tested on Redmi 13C. Do not provide its download link until the entire product and all release gates are complete, as explicitly requested.
- Previous matching Tool Worker run `45028952176` had all six jobs successful.
- Implemented `backend/agent_gateway/agent_tool_loop.py`: strict JSON envelopes for final responses/tool calls, exact key validation, safe relative input paths, bounded results, maximum 3 tool executions per agent run, and untrusted-data labeling for returned tool results.
- Connected `POST /v1/agents/{agent_id}/run` to the loop. The model receives a server-injected JSON-only protocol and the canonical playbook operation list; tool requests are dispatched through the existing server-side allowlisted dispatcher with server-generated UUID job IDs. Disallowed operations are rejected by the dispatcher; worker failures are returned as bounded unavailable/rejected status rather than simulated success.
- Added loop unit tests for parsing, traversal rejection, one tool round-trip and the hard call budget. Added gateway integration coverage that mocks provider output and verifies an Atlas `apk.inspect` tool call is automatically dispatched and the final answer is returned.
- Initial CI run `45030140784` failed 3 gateway tests because legacy provider mocks still returned plain prose rather than the new JSON final envelope, and one prompt assertion expected the previous disabled-tool wording. Updated those fixtures/assertions and added the automatic dispatch integration test. Do not count the failed run as green.
- Latest CI runs for head `3df9601363d22b1c85663595b28a80078b44c297`: Agent Core `45030318233`, Tool Worker `45030318148`; pending at checkpoint update. Poll both before claiming success.
- Important remaining limits: no live provider key is configured; no live worker host/token or upload/staging API exists; therefore automatic tool dispatch is implemented and mocked in CI but real worker jobs cannot yet run. Worker isolation/resource limits, persistent task/tool audit, job cancellation/retry, production hosting/Postgres/object storage, Scout/YouTube verification, Remote Agent features and Redmi 13C physical tests remain pending.
- Progress estimate: approximately 39% (rough planning estimate only; not a completion guarantee). Continue in small verified increments; keep free-only provider policy, no paid resources, no secrets in chat/source, and do not merge PR #1.


## UAA Resume Checkpoint — 2026-11-22 (tool audit milestone)
- Branch: `work/universal-ai-assistant-foundation`; Draft PR #1 remains open and unmerged.
- Added `backend/agent_gateway/tool_audit.py`: persistent SQLite audit store for local/private-volume deployments and PostgreSQL mode via `UAA_DATABASE_URL`; 30-day retention; bounded event metadata allowlist; no prompt bodies, file contents, raw worker logs, credentials or secrets are persisted.
- Agent runs now record `task.started`, `tool.requested`, `tool.completed`, `tool.failed`, `task.completed`, and `task.failed` events. Provider ID/model, finish reason and bounded error code only are recorded.
- Added owner-session-only `GET /v1/admin/tool-audit?limit=50&task_id=...` endpoint (limit 1–200). Legacy gateway token does not authorize this endpoint.
- Added tests for SQLite persistence, event validation, 30-day retention, agent task audit and owner-only route access. Added `UAA_TOOL_AUDIT_DB_PATH=/data/uaa-tool-audit.sqlite3` to `.env.example`. Docker gateway image includes `tool_audit.py`.
- Latest code commit before this checkpoint update: `8607cdf169747e37c91210c729b8b601157a83cc`.
- CI history: Agent Core run `45030672234` had gateway tests and unit tests successful, but the Android build was later cancelled while in progress. Tool Worker run `45030672274` completed successfully (all six jobs). Later runs `45031780593` / `45031787048` showed immediate job failures with no runner assignment/steps (runner_id 0 / steps null); these are infrastructure/runner allocation failures, not reported test assertions. A later run `45031902664` was cancelled. Re-run the latest CI once GitHub allocates runners; do not mark latest code green until then.
- The earlier Android debug APK build on run `45028952217` completed and artifact upload succeeded. It is not a final release and has not been physically installed/tested on Redmi 13C. Do not share APK link until all product work and release tests are complete.
- Important limits unchanged: no live provider credentials, worker host/token, upload quarantine/staging endpoint, production hosting, database or object bucket. The tool-call loop and audit path are code foundations; real worker jobs still need deployment and device/E2E validation.
- Progress estimate: approximately 41% (planning estimate only). Next: re-run CI; add durable worker job lifecycle (queued/running/completed/failed/cancelled), cancellation and retry policy; then implement upload quarantine and sandbox enforcement. Keep free-first, no paid resources without explicit approval, and never merge PR #1.


## UAA Resume Checkpoint — 2026-11-22 (job cancellation extension)
- Added owner-only cancellation for in-flight typed tool jobs: `POST /v1/admin/tools/jobs/{job_id}/cancel`.
- Gateway cancellation first verifies that the UUID belongs to an audited `tool.requested` event and has no terminal audit event; then it calls the private worker's authenticated cancellation endpoint. Completed/failed/already-cancel-requested jobs are rejected.
- Added private worker bridge `cancel_job`, maps worker HTTP 409 to a cancellation result for the active tool loop, and records `tool.cancel_requested` / `tool.cancelled` audit events. No public worker token or direct worker URL is exposed.
- Added tests for worker cancellation request shape, audit cancellability before/after terminal events, and owner-only gateway cancellation behavior.
- Current latest code commit before this checkpoint update: `0a42d772549af4a8c82e62a8f984867f1385df78`.
- CI continues to report immediate job failures with no runner assignment and no steps (for example Agent Core run `45032196957`); prior fully executed tests on run `45030672234` showed Gateway and unit tests passing, but its APK job was cancelled. Tool Worker run `45030672274` completed all six jobs successfully. Latest cancellation/audit changes have not yet had a full test execution due to GitHub runner allocation failure; rerun when a runner is available.
- Latest feature scope still does not include a live worker deployment, provider key, artifact upload/staging, production database/hosting, or Redmi 13C physical test. APK download remains withheld until all requested features and release tests are complete.
- Updated rough progress estimate: ~42%. Keep PR #1 Draft/unmerged, use free-only resources, and do not create external paid resources.


## Admin task / worker activity view — 2026-11-22
- Added typed mobile gateway-client methods for the owner-only task/tool audit endpoint and worker-job cancellation endpoint. Both enforce bounded inputs; cancellation requires a UUID and validates the server response.
- Added an Admin screen activity panel showing the latest 100 server audit events: task lifecycle, agent, operation, status, timestamps and abbreviated job IDs. It intentionally never renders prompts, uploaded bytes, credentials or raw worker logs.
- The panel exposes Cancel only for a tool.requested job with no recorded completion, failure, cancellation request or cancellation event. The gateway remains authoritative and re-checks job state before contacting the private worker.
- This view reports actual gateway audit events only; local AsyncStorage task queue entries are still explicitly separate and are not presented as remotely executed work.
- Typecheck / Android build has not yet run for this commit. Latest GitHub Actions runs 45032287229 and 45032287264 failed before any steps were assigned (runner_id=0 / steps=null); treat as runner allocation infrastructure failure, not a passing test.
- Draft PR #1 remains open and unmerged. No live gateway/worker deployment or physical Redmi 13C verification is claimed. Estimated progress remains approximately 43%.


## Cancellation lifecycle race fix — 2026-11-22
- Fixed gateway cancellation event ordering: tool.cancel_requested is persisted before the private worker call, so a fast worker completion cannot be misrepresented as preceding the cancellation request.
- Added tool.cancel_failed audit events for worker HTTP failures and jobs no longer running. Failed cancellation can be retried; a job with a terminal completed/failed/cancelled event cannot be cancelled again.
- Made per-job audit timestamps strictly increasing even when multiple transitions occur within the same wall-clock second, for deterministic event ordering in SQLite and PostgreSQL.
- Added tests for same-second ordering, failed-cancel retry eligibility, terminal-state rejection, and gateway failure audit behavior.
- Static review only so far. GitHub Actions latest run 45032914619 failed with empty step lists and no runner assignment; do not interpret as test failures or passes. A retry of mobile-typecheck was accepted but again completed without steps. Re-run full CI when runner allocation recovers.
- Rough project progress remains approximately 44%; no production gateway/worker or Redmi 13C test is claimed.


## Atomic cancellation and audit ordering hardening — 2026-11-22
- Added `tool_audit.begin_cancellation(job_id)`: claims cancellation and writes the cancellation-request event in one transaction before calling the private worker. SQLite uses `BEGIN IMMEDIATE`; PostgreSQL uses a transaction-scoped per-job advisory lock. Duplicate concurrent cancellation requests are rejected.
- Added retry semantics: a recorded `tool.cancel_failed` permits another cancellation attempt, but any terminal tool event permanently blocks cancellation. Worker HTTP failures and not-running responses are audited without storing response bodies or secrets.
- Audit event timestamps are made strictly increasing per job under the same SQLite write lock / PostgreSQL advisory lock, so same-second event ordering is deterministic. Fixed the first-event PostgreSQL schema ordering so the table is created before querying the existing maximum timestamp.
- Added unit and gateway tests for single-use cancellation claims, retry after failure, terminal-state denial, duplicate cancellation denial and event ordering.
- Latest Actions runs 45033880995 (Agent core) and 45033880990 (Tool worker) both failed before any runner steps were assigned (`steps=null` for every job). This is still a GitHub runner allocation/infrastructure problem; the changed code has not yet been CI-verified.
- Branch remains feature-only; PR #1 remains open, Draft and unmerged. Estimated project progress approximately 44%.


## Owner-authenticated artifact quarantine API — 2026-11-22
- Added raw binary streaming upload endpoint for APK and source ZIP artifacts. It validates content type and declared/observed byte limits, spools large uploads to disk, computes SHA-256 through the private ArtifactStore, validates ZIP/APK structure, and stores all accepted files in quarantine.
- Added owner/workspace-scoped artifact metadata lookup and owner deletion endpoints. API responses expose only safe metadata (artifact ID, type, display name, size, digest, status and expiry); no storage key, filesystem path, public URL or raw bytes are returned.
- Quarantined artifacts are not exposed to worker reads; scanner approval is still required by ArtifactStore.open_for_worker. This upload API does not yet automatically enqueue or run a scanner job and must not be described as malware scanning complete.
- Gateway image now includes the trusted artifact store/audit modules and boto3 for optional private S3-compatible managed storage; PostgreSQL mode still fails closed without private object-storage configuration.
- Added gateway tests for owner-only upload, quarantine status, metadata lookup, deletion, malformed archive rejection and declared-size rejection. CI remains unverified because Actions runners have not been assigned in recent runs.


## Upload API integration hardening — 2026-11-22
- Added local source-tree module-path fallback for the broker ArtifactStore import, while keeping the gateway container's flat module copies supported.
- Upload endpoint uses raw binary streaming rather than multipart parsing. It enforces allowed content types, Content-Length and observed streaming byte limits, spills larger request bodies to a temporary file after 8 MiB, and calls ArtifactStore in a worker thread.
- Upload, metadata lookup and deletion all require a signed owner session and derive actor/workspace from the authenticated principal; callers cannot supply identity fields. Only safe metadata is returned.
- API accepts APK or source ZIP and stores it as quarantined. No worker read, scan approval, or public file URL is provided by these routes.
- Gateway image copies the private artifact store and audit module and installs boto3 for optional managed private S3 storage. PostgreSQL mode remains fail-closed unless private object-storage settings are configured.
- Added tests for owner-only upload, quarantine metadata, digest lookup, deletion, invalid archive and oversize rejection. Tests have not run: latest available Actions jobs still complete without runner steps (`steps=null`).
- Rough project progress updated to approximately 45%. Mobile file-picker wiring, broker queue integration, scanner orchestration, live deployment and device verification remain pending.


## Standing continuation instructions — confirmed 2026-11-22
- When the user says only “পরবর্তী কাজ করো”, continue the next safe UAA implementation tasks without asking them to repeat the project rules.
- Immediately investigate and fix bugs or blockers discovered during implementation; batch independent safe work where practical; add regression tests; retry verification when the infrastructure permits; never label unexecuted tests as passing.
- Every user-facing progress update must include a rough overall completion percentage and clearly distinguish implemented, tested, deployed and physically verified work.
- Keep free-first/no-paid-resource constraints, never request or expose secrets, keep PR #1 Draft/unmerged, and withhold APK download links until all planned features and release/device checks are complete.
- Work is performed during active conversations; do not imply background execution after the chat is closed.


## Latest continuation checkpoint — 2026-11-22
- Durable broker queue integration added to the gateway: owner-only job creation requires an existing scanner-approved artifact, exact operation/artifact type match, and authenticated actor/workspace identity. Idempotency keys prevent duplicate submissions.
- Owner-only job status and cancellation endpoints are wired to JobStore. Cancellation revokes broker leases and is audited.
- Gateway Dockerfile packages broker/job_store.py.
- Regression tests cover quarantined-artifact denial, approved-artifact idempotent submission, job lookup/cancellation, and artifact type mismatch.
- Not yet implemented: automatic scanner orchestration, scanner engine execution/attestation service, worker polling/lease heartbeat, approved-artifact staging to worker filesystem, and live worker result callback. Do not imply jobs are executing yet.
- Prior branch head: e775e9c20bfc5109473fbc95e1f08d1855b050a2. Refresh head after commits.
- Approximate overall progress: 47%. PR #1 remains Draft and unmerged; no deployment or physical Redmi 13C verification.


## Verification after durable broker integration — 2026-11-22
- Latest CI runs triggered by broker integration: Tool Worker run 45035436208 and Agent Core run 45035436250 both ended in failure before any job steps were assigned (steps=null for every job). This is consistent with the known GitHub runner-allocation failure; it is not evidence that tests passed or that a test assertion failed.
- Static source review confirms the gateway imports JobStore from the broker module, the gateway Dockerfile copies both job_store.py and audit_log.py, and the new API derives actor/workspace exclusively from the signed owner session.
- The gateway integration tests are committed but remain unexecuted. Do not mark this change CI-tested until a runner executes the workflow steps.
- New UAA_JOB_DB_PATH=/data/uaa-jobs.sqlite3 setting is documented in the gateway .env.example; deployment must mount a persistent private volume or configure managed PostgreSQL.
- Overall estimate approximately 47%. Scanner engine orchestration, worker dispatch/polling and artifact staging remain the next blocking implementation items; no live execution or deployment is claimed.


## Worker lease reliability hardening — 2026-11-22
- Fixed a static import-time defect found during review: ArtifactJobRequest was referenced by the gateway route but its Pydantic model declaration was missing. Added a strict allowlisted request model with a bounded idempotency key.
- Added JobStore.renew_lease() so long-running tool tasks can extend their lease while retaining the same opaque worker token. Renewal validates the current worker/token/status/expiry and writes a hash-chained job.heartbeat audit event in the same transaction.
- Added regression tests for valid renewal, token continuity, audit-chain integrity, and rejection of expired lease renewal.
- Not yet a live worker loop; the next step is trusted scanner composition plus durable broker worker execution/staging. CI and runtime execution remain unverified until runners execute actual steps.
- Estimated overall progress approximately 49%.


## Trusted APK scanner orchestration API — 2026-11-22
- Added an owner-authenticated artifact scan endpoint for quarantined APKs. It composes the existing MobSF client + ArtifactScannerAdapter and runs off the event loop.
- Approval requires an operator-installed `MOBSF_VERDICT_POLICY=module:function` callable. The gateway does not infer approval from MobSF score or findings; missing/invalid policy or scanner settings fail closed and keep the artifact quarantined.
- The gateway image now includes scanner adapter/MobSF client/backend/config modules. Added policy-loader and gateway regression coverage for missing-policy fail-closed behavior.
- Source archives intentionally remain unsupported by this MobSF APK route; no automatic source-archive approval is created. No live MobSF service or policy has been configured or tested.
- Approximate overall progress: 50%. CI remains blocked before runner steps; all new code is committed but unverified by CI.


## APK scanner API configuration documentation — 2026-11-22
- Documented the owner-only APK scan route and the required operator-installed MOBSF_VERDICT_POLICY module:function setting. No built-in score threshold or implicit approval policy exists; missing configuration remains fail-closed.
- Gateway .env.example now shows the optional policy setting without credentials or a fabricated policy.


## Current turn final verification — 2026-11-22
- Static review caught and fixed a missing `ArtifactJobRequest` Pydantic declaration referenced by the newly added broker-job endpoint; without it the gateway module would fail at import time.
- Static review also corrected the dotted-module policy validation regex and fixed the test's temporary ModuleType fixture.
- Confirmed `job.heartbeat` is in the audit allowlist, and `renew_lease` validates an unexpired active lease before extending it with the same token and a hash-chained heartbeat event.
- Scanner API accepts only APK artifacts and requires an operator-installed trusted Python policy callable plus MobSF HTTPS settings. It does not auto-approve on a numeric score; source archives are not covered by this endpoint.
- Latest CI runs 45036430573 (Agent Core) and 45036430584 (Tool Worker) again failed with `steps=null` for all jobs; no runner executed the test suites. Changes remain CI-unverified and not deployed.
- Current approximate overall progress: 50%. Next major implementation: durable worker consumer with safe artifact staging, lease heartbeat integration, cancellation relay and result callback; then scanner path for source archives and mobile Admin controls.


## Durable broker consumer implementation — 2026-11-22
- Added `backend/broker/worker_consumer.py`: claims a durable JobStore lease, marks the job running, opens only an approved owner/workspace-scoped APK through ArtifactStore, verifies the job SHA-256 against scanner-attested metadata, re-hashes bytes while staging, and writes to a UUID-scoped private workspace.
- Added private typed worker dispatch over HTTPS, bounded response handling, structured result persistence, lease renewal during long worker execution, broker cancellation polling and cancellation relay to the private worker endpoint. The consumer does not pass shell commands or client-supplied filesystem paths.
- First implementation deliberately executes only APK operations. Source-archive operations fail closed; no ZIP extraction or source approval is attempted before a trusted source scanner/policy exists.
- Added symlink-aware workspace root/parent checks and safe cleanup to avoid following a replaced or symlinked job directory.
- Added consumer tests for private HTTPS endpoint validation, symlinked workspace rejection, digest-verified staging, result persistence, lease heartbeat, cancellation relay and source-archive fail-closed behavior.
- Added `httpx==0.28.1` to broker dependencies, `consumer.Dockerfile` (unprivileged UID 10002), and a CI step to run broker tests and build the consumer image. README documents shared broker/artifact storage, shared worker workspace, private TLS endpoint and required environment variables.
- Runtime is not deployed: no shared volume, TLS proxy, private network, service host or secrets are configured. The Dockerfile is a build target only; no consumer process has executed a real queued job.
- CI run 45037668273 (Tool Worker) and 45037668145 (Agent Core) failed with empty step lists; broker-tests job 137254911582 returned `steps=null`. No runner executed tests or Docker build. Treat the code as CI-unverified, not passing.
- Draft PR #1 remains open, Draft and unmerged. No live gateway/worker, production database/object storage or Redmi 13C physical test is claimed.
- Current branch head at this checkpoint: `e134bf09b128d5a06f80c44bcc6ce668d7f07f8f` before this checkpoint documentation commit; refresh the branch head before further edits.
- Approximate overall project progress: 52%. Next work: source archive scan + trusted verdict policy, worker/consumer deployment wiring with private TLS/shared volumes and container hardening, then mobile Admin artifact/job controls and end-to-end verification.


## Source archive scanning, specialist routing and Admin workspace — 2026-11-22
- Added `backend/broker/source_archive_scanner.py`: source ZIP quarantine scanner uses one-use ArtifactStore scan lease, re-hashes exact bytes, safely extracts without `extractall`, rejects traversal/absolute/drive/dot/empty path components, duplicate paths, symlinks/special files, encryption, excessive entry count/depth/expanded size/compression ratio, and cleans the UUID-scoped workspace.
- Source scan calls all three typed scanner operations (Semgrep, redacted Gitleaks, Trivy) through the dedicated private SecurityScan worker. All three must return bounded valid completed responses and exact tool versions before the trusted server-side `SOURCE_VERDICT_POLICY=module:function` is called. Policy must explicitly return `approved` or `rejected`; no implicit score threshold. Missing config, worker failure, digest mismatch, invalid version/report or unsafe archive leaves the artifact quarantined.
- Worker scanner response now includes actual CLI version metadata. Trivy runs with `--offline-scan` and a dedicated read-only `TRIVY_CACHE_DIR=/opt/trivy-cache`; operator must mount a verified current DB or scan fails closed.
- Durable consumer now safely stages approved source ZIPs and dispatches source operations; APK inspect, JADX/APKTool, and Semgrep/Gitleaks/Trivy are routed to separate general, reverse-engineering and security worker endpoints. Missing specialist endpoint fails closed. Lease-loss/worker failure relays cancellation; worker response bodies are streamed with strict byte caps.
- Broker result persistence now allowlists structured metadata only and strips raw stdout/stderr. Source results retain redacted summaries and scanner versions.
- Added owner-only artifact/job history store methods and gateway GET endpoints. Mobile Admin now supports Android Document Picker APK/ZIP upload, bounded local upload sizes (128 MiB APK / 256 MiB ZIP), quarantine scan, typed job submission, manual status refresh, cancellation and owner-scoped history. Private artifact/job state clears when owner session locks.
- Added gateway-client API methods and tests, source scanner tests (safe extraction, traversal, symlink, duplicate path, digest mismatch, rejected/missing policy, worker failure), consumer tests (source staging, specialist routing, lease heartbeat/loss cancellation, result redaction), worker tests (offline Trivy flag and version attestation), and gateway tests for source scan and owner-scoped history. Gateway Dockerfile now packages the source scanner module; mobile package adds `expo-document-picker`.
- Deployment remains pending: no gateway/worker/consumer hosts, TLS CA, private service network, shared `/workspaces` mount, worker tokens, MobSF service, source verdict policy module, or verified Trivy cache are configured. No live scan/job has been run. Per-job disposable isolation, network egress controls, disk quotas and production orchestration remain release gates.
- CI at branch head `f467f9967e3c5d26c2baa14f9f7ac799179cdca5`: Agent Core run 45041942696 and Tool Worker run 45041942698 both failed before runner steps; all inspected jobs returned empty step lists. No test/typecheck/Docker build executed. Code remains CI-unverified.
- Repository housekeeping: one source-scanner file creation omitted the feature-branch argument and briefly landed on `main`; it was immediately reverted by deleting that file. The current `main` tree was verified not to contain the file; the add/revert pair remains in main history. All UAA feature implementation is on `work/universal-ai-assistant-foundation`.
- PR #1 remains open, Draft and Unmerged. No APK link is to be shared before the full project and end-to-end verification gates are complete.
- Current approximate overall UAA progress: 57%. Feature implementation code head before the two documentation-only checkpoint commits: `f467f9967e3c5d26c2baa14f9f7ac799179cdca5`; refresh the branch ref before the next code change.


## Resume continuation — source scan hardening, Admin live status — 2026-11-22
- Re-verified PR #1: open, Draft, Unmerged; feature branch head 0e556ff13381b34d67f4d38615b204510f3d8fbf.
- Source ZIP extraction now rejects empty path components (for example src//main.py) in addition to traversal, absolute paths, dot segments, duplicate members, symlinks/special files, encryption and resource-limit violations. Added regression coverage for empty components.
- Source scan artifact lease increased to 1,200 seconds because the scan invokes three separate specialist workers, each with a 310-second HTTP timeout / 300-second process ceiling. The mobile scan request has a 22-minute abort timeout, leaving a margin beyond the bounded backend lease. Gateway regression test asserts the long lease is used.
- Combined scanner version attestation is now bounded to the scanner adapter's 100-character limit before policy evaluation; oversized metadata fails closed. Added a regression test.
- Mobile Admin now automatically refreshes queued/leased/running broker jobs every five seconds, in addition to manual refresh and cancellation. Owner-lock clears artifact/job state.
- Mobile scan calls now carry an explicit bounded abort signal. Intentional reruns generate a fresh idempotency key, while a repeated network request for the same call remains protected by the gateway's idempotency key.
- These are source-code and test additions only. CI workflows for head 0e556ff13381b34d67f4d38615b204510f3d8fbf (Agent Core 45045995258, Tool Worker 45045995110) again failed before runner allocation; inspected prior same-head jobs had no runner name and zero steps. No tests, typecheck, Docker builds or APK build ran in CI. Treat all latest changes as CI-unverified, not as test-passing.
- No live gateway, MobSF, worker or consumer deployment; no live source scan; no TLS CA/shared workspace mount or trusted source policy configured; no Redmi 13C physical verification. Keep release gates unchanged.
- PR #1 remains Draft and Unmerged. Do not provide APK download until the entire app, autonomous agent communication, and end-to-end verification are complete.
- Current approximate overall UAA progress: **59%**.


## Resume update — 2026-11-23
- Continued from source archive scanner / mobile Admin integration.
- Hardened ZIP extraction to reject empty path components after normalization; added regression test.
- Bounded combined scanner-version attestation before trusted policy approval; added fail-closed test.
- Source APK scanner lease extended to 1200 seconds for the three-scanner workflow; gateway test asserts the configured lease.
- Mobile scan request now has a 20-minute abort timeout; intentional rescan uses a fresh idempotency key.
- Added owner-scoped artifact/job history APIs and mobile history refresh; active job polling every 5 seconds.
- Trivy source scans run offline; operator must preload a trusted DB.
- Latest CI reruns on 2026-11-23 still failed before runner allocation (runner_name empty, steps empty) for both Agent Core and Worker workflows. This is infrastructure/no-runner failure, not evidence of test assertion failures.
- CI is unverified for latest changes. No deployment, live scanner, physical Redmi 13C test, or APK release.
- PR #1 remains Draft and Unmerged.


## Resume update — 2026-11-23 (worker response integrity)
- Refreshed branch and PR before continuing: PR #1 is still open, Draft and Unmerged; the feature branch remains `work/universal-ai-assistant-foundation`.
- Reviewed the durable worker consumer, source archive staging/scanning path, private specialist-worker routing, lease renewal, cancellation relay, worker Dockerfiles, mobile Admin history/polling and gateway scan route.
- Found and fixed a worker-response integrity gap: the consumer previously checked only the status field and could accept a response with a different/missing job ID or operation. `_validate_worker_payload` now requires the exact leased job ID and requested operation, as well as a valid terminal worker status, before any result is persisted.
- Added regression coverage for wrong job IDs, wrong operations, missing identity fields and invalid statuses.
- Changes committed on the feature branch: consumer `529c3d0a7fb3559013e17617bf71388cb28f225b`; regression test `1526104b8f9badfad8b237b7b4eb993c7cb962de`.
- CI was triggered for the latest commit (Agent Core run 45100899135; Tool Worker run 45100899031), but both failed before any job steps executed. The inspected unit-tests and broker-tests jobs have empty step lists. No tests, typecheck, image build or APK build executed; latest code remains CI-unverified.
- The source scan route correctly selects `SOURCE_VERDICT_POLICY` for source archives and requires the three specialist scanner reports before policy evaluation. This is code inspection only, not a live scan.
- No gateway/consumer/worker deployment, trusted scanner policy, live scanner database, private TLS network, shared volume, physical Redmi 13C verification or release APK is available/confirmed.
- PR #1 remains Draft and Unmerged. No APK download link until the full application, coordinated AI agents and all end-to-end release gates are complete.
- Approximate overall UAA progress remains **59%**; this integrity fix improves correctness but does not close deployment or verification gates.


## Resume update — 2026-11-23 (private worker deployment + shared workspace)
- Added `backend/broker/compose.workers.yml`: a private broker consumer plus three specialist workers (general APK inspect, reverse-engineering, source scanner). No public ports; workers are on an internal-only network. Broker has a separate egress network for managed PostgreSQL and private object storage.
- Added TLS-only worker endpoints with operator-provided internal CA/certificate/key paths, three independent worker tokens, shared private PostgreSQL + S3-compatible artifact store, offline read-only Trivy DB volume, read-only root filesystems, dropped capabilities, no-new-privileges, PID/memory/CPU limits and tmpfs.
- Added deployment prerequisites and exact startup/validation instructions to `backend/broker/README.md`. This is a template only: no secrets, certs, database, object bucket, Trivy DB or deployment exists yet.
- Added `private-worker-compose` CI job in `.github/workflows/tool-worker.yml`. It runs Docker Compose config validation and asserts no published ports, read-only filesystems, dropped capabilities, no-new-privileges, internal worker network, broker egress separation and expected shared mounts. CI execution is not yet confirmed; the GitHub connector's commit-run query returned no PR runs for the newest head and does not expose a workflow-dispatch action.
- Fixed cross-container workspace permission incompatibilities: broker UID 10002 joins worker GID 10001; worker images initialize the shared workspace as setgid group-writable; consumer job dirs and worker outputs use group-writable modes; source archive scan staging now uses group-readable files and setgid directories. Added regression tests for workspace mode and source scanner tree permissions.
- Important design note: workers have no egress network; broker has egress only to reach managed DB/object storage. Docker Compose limits are guardrails, not per-job disposable VM isolation. TLS SAN must cover `general-worker`, `reverse-worker`, `source-worker`.
- Code changes are committed to `work/universal-ai-assistant-foundation`; PR #1 remains Draft and Unmerged. Latest commit is recorded in GitHub after this checkpoint update.
- CI, Docker image builds, live TLS probe, real DB/S3/Trivy cache, worker deployment, live agent tool-call, two-agent communication and Redmi 13C tests remain unverified.
- Approximate overall progress: **65%**. This is an engineering estimate, not a test or deployment completion claim.


### Follow-up details after the private worker stack checkpoint
- Source-archive scan staging now creates the job/source tree with setgid group permissions and source files mode `0640`, so the private scanner can read them across the shared volume. The gateway scanner must mount `uaa-worker-workspaces` at `/workspaces`, join group `10001`, and connect to the private source worker over the internal TLS CA; these exact prerequisites are documented.
- Compose now gives the broker consumer a separate egress network for managed PostgreSQL/object storage while specialist workers remain only on the internal worker network. Shared workspace volume has stable name `uaa-worker-workspaces` for gateway attachment.
- CI smoke checks were added to the three worker image builds to verify `/workspaces` is group-writable/setgid; the compose validation job checks network, mount, no-public-port and container hardening invariants.
- Latest observed CI for code head `23e76bcb4e7aaa7c88c1c33b876605e11de2b131`: Tool Worker run `45103001656` and Agent Core run `45103001670` both failed before job steps; selected jobs have empty step lists and logs are unavailable. This is still runner/infrastructure-level and does not represent test assertions. No CI tests or builds ran.
- The newest code is therefore committed but CI-unverified. PR #1 remains Draft/Unmerged. Estimated project progress remains **65%**.


## Resume update — 2026-11-23 (coordinated agent team API)
- Refreshed PR #1 and confirmed it remains open, Draft and Unmerged on `work/universal-ai-assistant-foundation`.
- Added `backend/agent_gateway/agent_team.py`: validates bounded team plans (maximum eight tasks), agent/task identities, dependency references and cycles before execution; executes dependency-first; passes bounded peer findings to dependent agents as untrusted data; blocks tasks whose prerequisites fail while allowing unrelated work to continue; invokes a separate Skeptic review when required and fails closed on malformed reviewer output.
- Added owner-authenticated `POST /v1/teams/run` to the gateway. Every agent still executes through the existing server-side provider adapter and canonical playbook; optional artifact context is passed through the existing approved-artifact gate. No new public or unauthenticated agent execution route was added.
- Added unit tests for dependency handoff, dependency failure/blocking, invalid plans, Skeptic independence and response identity, plus route tests for owner-session enforcement, team handoff and independent review.
- Added gateway README documentation. No provider keys, paid services, deployment, live AI run or APK build was performed.
- Verification status: source and test files are committed, but test suites have not yet been executed in this environment. Previous GitHub Actions runner failures remain an external verification blocker; do not describe these tests as passing until a runner actually executes them.
- Next: review endpoint/model limits and test discovery, inspect worker consumer terminal-state/retry behavior and mobile client integration, then attempt CI only if runner availability has recovered.
- Approximate overall UAA progress: **67%** (engineering estimate; coordinated execution code now exists, but live provider, worker, deployment and physical-device gates remain open).


### Follow-up — mobile team API client
- Added typed `runRemoteTeam()` to `packages/agent-core/src/gateway-client.ts`; it validates task count, IDs, agent assignments, dependency references, artifact ID, output token bounds and the independent-review rule before sending an authenticated request to `POST /v1/teams/run`.
- Added gateway-client tests for signed-session transmission, dependency handoff payload, and rejection of malformed plans before network access.
- This is a client API only; the mobile UI has not yet been connected to the team-run flow. No live provider call or runtime test is claimed.


### Follow-up — Team tab workflow integration
- Connected the mobile Team tab to `runRemoteTeam()` with two bounded plans: Research (Scout → Verity → Echo) and Engineering (Atlas → Pixel → Forge → Sentinel), each requiring independent Skeptic review.
- The UI reports per-agent status and review outcome in the chat history. It explicitly says that this workflow does not yet modify GitHub files or execute code changes.
- Added an owner-lock abort controller for team requests and clears team goals/results when the session locks. No team report is persisted to disk.
- Updated the Home status copy and gateway README to reflect the new source-code capability without claiming live provider execution.
- CI and mobile TypeScript/Android build remain unverified; no live provider key, worker deployment or device test is configured.
- Approximate overall UAA engineering progress: **69%**.


### Follow-up — gateway image and final static review
- Added the new `agent_team.py` module to `backend/agent_gateway/Dockerfile`; without this copy, the container would fail to import the gateway after the new endpoint was added. The existing CI Docker build + `/health` smoke test will cover this when a runner is available.
- The mobile Team tab now aborts its in-flight request when the owner session locks, clears team goals/results, and suppresses the abort error from overwriting the lock message.
- Reviewed the durable consumer's stage/lease/worker/cancel/result path and found no additional safe patch to make without runtime or integration evidence; no live worker was available.
- Rechecked PR #1: open, Draft, Unmerged. Latest head at this checkpoint is the current feature-branch head. GitHub reports no workflow runs and no combined status entries for the newest commit, so the newly added tests, mobile typecheck, Docker image build and APK build remain unexecuted/unverified.


## Resume update — 2026-11-23 (AI proposal workflow and review hardening)
- Added owner-authenticated `POST /v1/agents/{agent_id}/propose`, restricted to Atlas, Forge and Sentinel. The owner selects one project path and goal; the gateway reads that file, bounds its context, asks the selected agent for a strict complete-file JSON draft, checks exact path match and content/message bounds, then creates a pending GitHub proposal. It does not commit.
- Added a typed mobile client method and a Tools-tab proposal form with engineering-agent selector, target path and goal. The UI opens the full pending proposal preview; approve/reject remain separate explicit owner actions.
- Added backend route tests for pending proposal creation, path mismatch rejection and disallowed agent rejection, plus client tests for authenticated payload and local path validation.
- Hardened team-review status: a failed/blocked task now makes independent review explicitly failed/skipped rather than leaving a misleading pending status. Missing reviewer also fails closed. Provider exception details are no longer returned to the user as raw error strings.
- Added regression tests for the review fail-closed cases.
- Static review found that the team-run endpoint remains synchronous and does not yet provide durable team-run records, live progress polling or a server-side cancellation endpoint. Mobile AbortController only stops waiting from the client; it must not be described as confirmed backend cancellation. These are still open tasks.
- Live AI provider calls remain blocked until a supported free-tier provider model and server-side credential are configured. No credential was supplied or added. The existing free-only provider policy remains enabled.
- Worker deployment, persistent team-run lifecycle, live provider test, CI execution and Redmi 13C physical verification remain pending.
- Latest changes are committed only to the existing feature branch; PR #1 remains Draft and Unmerged. Do not publish APK.
- Approximate engineering progress: **71%**; this is not a test or deployment completion percentage.


## Resume update — 2026-11-23 (persistent team run lifecycle)
- Replaced the synchronous `POST /v1/teams/run` response with an owner-authenticated 202 queue acknowledgement and a persistent run ID.
- Added `team_run_store.py`: private SQLite persistence for owner/workspace-scoped run status, current task, progress events, final report and sanitized error code. Database path is configurable with `UAA_TEAM_RUN_DB_PATH` and defaults to `/data/uaa-team-runs.sqlite3`; Docker image packages the module and creates/chowns `/data`.
- Added owner-scoped `GET /v1/teams` history, `GET /v1/teams/{run_id}` live status, `GET /v1/teams/{run_id}/events` recent progress, and `POST /v1/teams/{run_id}/cancel`.
- The mobile client now polls persistent status, reports latest task events, requests backend cancellation on AbortController cancellation, and loads saved owner-scoped run history. Owner lock attempts server cancellation before revoking the owner session.
- Added cancellation handling for tasks cancelled before their first event-loop step, idempotent terminal state transitions, explicit interrupted status after gateway restart, and progress events for blocked tasks/reviewer failures.
- Added store, API and client tests for persistent run state, owner scoping, status/events, cancellation, restart interruption and polling. No tests have executed yet.
- Important deployment limit: current executor uses in-process asyncio tasks plus SQLite. It is single-process/single-replica only; unfinished work is marked interrupted on restart, not resumed. This is persistent status/history and best-effort cancellation, not a distributed Postgres-backed job executor. A shared database queue/lease worker is still required before horizontal scaling or claiming crash-resumable execution.
- Live provider calls still require a server-side free-tier Gemini credential and an accessible gateway; none has been supplied or deployed. Private APK/source workers and object storage are also not deployed.
- Latest CI remains blocked before runner allocation: all jobs in the latest run have `runner_name=""` and `steps=[]`; this is infrastructure failure, not evidence that code tests passed or failed.
- PR #1 remains Open, Draft and Unmerged. Main branch unchanged. No APK link.
- Approximate engineering progress: **74%**; this does not represent verified or deployed completion.


### Follow-up — deployment topology and privacy gate
- Added `backend/agent_gateway/compose.gateway.yml`: private gateway ingress separated from worker-private and broker egress networks, no published ports, shared worker workspace/broker data volumes, read-only worker CA, resource limits, read-only root and dropped capabilities.
- Added `private-gateway-compose` CI validation for network separation, volumes, CA mount and security invariants. Compose has not yet been executed on a functioning GitHub runner.
- Added operator sequence for external network/volume creation, worker stack startup, gateway startup and reverse-proxy attachment. No cloud infrastructure, PostgreSQL, object storage, DNS, certificates, secrets or containers were provisioned/deployed.
- Added explicit free-tier data-sharing consent gate: Gemini free tier is disabled unless `UAA_ALLOW_FREE_TIER_DATA_SHARING=true`; the free-tier policy may permit provider use of submitted data to improve products. This avoids silently sending private repository/user data to the free provider. The user has not explicitly approved that data-sharing tradeoff, so no live provider call is enabled.
- Updated proposal protocol bounds to align with the model envelope: 8 KB current-file context, up to 20 KB generated replacement, bounded to 8,192 output tokens; provider/tool-loop output ceilings remain bounded. The shared proposal store retains its 64 KB cap for non-agent proposals.
- Added test for the free-tier privacy gate. CI remains blocked before runner allocation.


## Final continuation note — 2026-11-23
- Added owner-scoped `GET /v1/teams` history endpoint and mobile history list; tapping a saved run loads its persisted full report.
- Added recent task events to the status endpoint and mobile live status display.
- Owner cancellation now attempts to cancel the server team task before revoking the session; the gateway cancellation handler also finds audited broker tool jobs created by that team and requests their durable cancellation. This remains best-effort for already-started external work.
- Added gateway Compose template and CI validation for ingress/worker/broker network separation. The gateway is not deployed.
- Free-tier Gemini consent is now explicitly gated off by default. Official Google pricing currently lists `gemini-3.8-flash` as free-tier, but also states free-tier data may be used to improve Google products. No live call is made without owner opt-in and server-side key configuration.
- AI proposal generation is restricted to 8 KB existing-file context and 20 KB replacement output, with 8,192-token ceiling and mandatory pending-owner approval.
- Latest Actions jobs continue to fail before runner allocation: `runner_name=""`, `steps=[]`. No tests, typecheck, Docker build or APK build have run in the latest attempts.
- Remaining external gates: explicit free-tier data-sharing decision; deployment credentials/infrastructure (PostgreSQL, private object storage, TLS CA/certs, worker tokens, GitHub credential, owner hash/signing secret); a distributed Postgres-backed executor to replace the single-process SQLite team runner; working GitHub Actions runners; and physical Redmi 13C testing. These cannot be honestly marked complete from repository edits alone.
- PR #1 remains Open, Draft and Unmerged; main branch remains untouched. No APK link.
- Approximate engineering progress: **76%** (estimate only; not test/deployment completion).


### Last hardening pass — 2026-11-23
- Mobile can now load a saved team run's persisted final report, not only list its status.
- Team cancellation now attempts to cancel any audited broker jobs created by member agents before finalizing the team as cancelled; broker-storage failure does not prevent team cancellation finalization.
- Added two-active-runs-per-owner/workspace limit and 30-day pruning of terminal team history; added regression coverage.
- Sanitized independent-reviewer exception messages to avoid leaking provider/server details.
- Increased structured response parsing limits only within fixed 100 KB final-text / 128 KB envelope ceilings; AI-generated file proposals remain capped at 20 KB with 8 KB current-file context.
- Added dummy TLS-file creation to config-only CI validation to avoid false Compose config failures from absent bind-mount paths.
- No code test/build has executed. Latest Actions jobs are still runner-infrastructure blocked (zero steps, no runner name).


### Domain and hosting constraint
- Existing DuckDNS domain: `merajuaa.duckdns.org`. DNS resolution, HTTPS certificate and reverse-proxy routing remain unverified.
- Hosting decision is still free-first. Render free Docker was rejected because it sleeps and lacks persistent disk; do not deploy the SQLite-backed team runner there. Northflank Sandbox was noted as potentially requiring a payment method. No hosting provider is definitively selected, and no paid service is authorized.


## Resume update — 2026-11-23 (CI runner blockage isolated)
- Latest source fix: commit 2aec14fa1b68b8aa92c93bc307d0e291bf6457fd corrected the worker image CI step so Docker build and workspace-permission smoke-test execute as separate shell commands.
- Latest documentation update: 0e2f7a5dd68d52243a2829f0556ba4ef48fc057e.
- Fresh Actions runs after the source fix: Tool Worker 45107896895 and Agent Core 45107896885. All 11 jobs failed before runner allocation (empty runner_name/runner_group_name, empty steps); job log download returned BlobNotFound. No tests, typecheck, Docker image build, APK build or smoke test ran.
- Prior run IDs 45107315175 and 45107315180 show the same pre-runner failure pattern.
- A public status check did not show an active GitHub Actions-wide outage. The exact cause is not exposed by the run/job APIs. Check the repository/account Actions settings and private-repository included compute/billing eligibility, and contact GitHub Support if those are enabled and within allowance. Do not enable paid usage or provision self-hosted runners without explicit owner approval.
- PR #1 remains Open, Draft and Unmerged; main is untouched. Do not rerun repeatedly until runner eligibility/availability changes.
- Estimated overall engineering progress remains 76% (estimate only; no test/deployment verification).


## Resume update — 2026-11-23 (GitHub Actions runner allocation retry)
- Rechecked latest feature-branch head `905a328ac16a3fe712ec33f241711894bb4df0ad` through workflow runs 45107990164 (Tool worker checks) and 45107990114 (Agent core checks).
- Both workflows failed before any step. Raw GitHub job metadata confirms `runner_id=0`, empty `runner_name`, empty `steps`, and completion within roughly 2–3 seconds. This is pre-runner failure, not a test assertion or source compilation error.
- Retried failed jobs (attempt 2) for both runs. The same pre-runner failure recurred; no logs or steps were created.
- The GitHub connector cannot inspect private account billing/Actions quota or account-level restrictions. Do not claim a confirmed GitHub outage or code fix. The exact root cause remains unresolved between hosted-runner provisioning and account/Actions usage restriction.
- Required account-side check: GitHub Settings → Billing and licensing → Usage → Actions; inspect included minutes/usage and any budget or usage-blocked status. If usage is not blocked, provide the run IDs and runner metadata to GitHub Support under Actions. No payment or paid hosting is authorized.
- Do not change runner labels or weaken workflows blindly; the current failure occurs before the runner reads the workflow steps. Continue code work only where it can be safely reviewed, and keep all changes on this feature branch. Latest code remains CI-unverified; PR #1 remains Draft/Unmerged; main unchanged; no APK release.


## Resume update — 2026-11-23 (billing quota evidence and pause handoff)
- User chose to pause UAA work until the next monthly GitHub included-usage reset; resume from this exact feature-branch state, not from a fresh project.
- User-provided GitHub Billing screenshots show the November 1–30, 2026 metered period, current metered usage $27.51 fully offset by $27.51 included/discounted usage, billable usage $0, and Compute usage $12.00 / $12.00 (100% consumed). Artifact retention is 0.2 / 0.5 GB (40% consumed). This is direct evidence that the displayed included Compute allowance is exhausted; it does not by itself show the account's payment-method status or explicit Usage blocked budget toggle.
- GitHub documentation states private-repository GitHub-hosted runner usage draws from included compute and additional usage is billed; standard GitHub-hosted runners in public repositories are free. If no valid payment method is configured, usage is blocked after included compute is consumed. Included compute resets at the start of the billing cycle. (Docs checked 2026-11-23.)
- Therefore, exhausted included compute is a strong and plausible explanation for the repeated pre-runner failures, especially if the account has no valid payment method or usage is blocked. It is not conclusively proven as the sole cause: job metadata exposes runner_id=0, no runner name and no steps, but no explicit billing rejection annotation. Account-level budget/payment-method state remains unverified.
- The screenshots do not show Codespaces compute/storage usage. Codespaces quota exhaustion is NOT confirmed from these images. GitHub Free personal Codespaces allowance is separate: 120 core-hours and 15 GB-month, reset at the start of the monthly billing period; inspect the Codespaces section independently.
- User plans to wait until the next cycle (expected 2026-12-01 00:00 UTC / 06:00 Bangladesh time for calendar-month metered usage), then test private-repository Actions again. Do not promise that this alone will resolve runner allocation; check billing usage and rerun one minimal safe workflow after reset.
- Keep repository private; no visibility change was requested or authorized. No payment method, paid plan, paid runner, hosting or spending is authorized.
- Preserve repository merajxxxx987-sketch/Ml, branch work/universal-ai-assistant-foundation, Draft PR #1 (open/unmerged), and keep main untouched. Latest source remains CI-unverified; no APK release.
- Verified last relevant workflow jobs again: Tool Worker run 45107990164 (8 jobs) and Agent Core run 45107990114 (3 jobs); all 11 jobs completed as failure with no logs/steps, consistent with failure before execution. Earlier attempts show runner_id=0 / empty runner metadata.
- On resume, first read this checkpoint, inspect current branch head and PR #1, then inspect Billing → Actions/Compute and Codespaces usage. After the cycle reset, run a single low-cost diagnostic workflow, confirm runner assignment, then proceed with full tests. Do not repeatedly rerun failing workflows before quota/account eligibility is restored.
- User's short resume phrase: “UAA কাজ চালিয়ে যাও — ১ ডিসেম্বরের পর আগের RESUME_CHECKPOINT.md থেকে শুরু করো।” If using a new chat, tell the assistant to read Universal-AI-Assistant/RESUME_CHECKPOINT.md on work/universal-ai-assistant-foundation before editing.


## Resume update — 2026-12-02 (Agent/Broker/Worker result lifecycle)
- Resumed on `work/universal-ai-assistant-foundation`; PR #1 remains Draft/Open/Unmerged. No changes were made to `main`. Do not merge without the owner's explicit instruction.
- Latest verified code commit: `ad5a6b05baff13fea9f010f8a19b6ef7e00ddfaa`.
- Worker result identity hardening from the previous checkpoint remains in place: worker responses must contain the exact job ID, a known string status (completed/failed/cancelled), and a matching operation when supplied. Dispatcher applies the same strict checks.
- New fix: `backend/agent_gateway/agent_tool_loop.py` now stops immediately when a trusted tool result is not `completed`. Failed, cancelled, rejected, unknown, malformed, queued, leased, running or pending results cannot be passed back to the model for a follow-up final answer. The loop returns `tool_failed` or `tool_pending` instead.
- New regression tests in `backend/agent_gateway/tests/test_agent_tool_loop.py` cover failed/cancelled/rejected/unknown and pending states, including malformed non-string status, and assert the model is not called a second time.
- New fix in `backend/agent_gateway/app.py`: Broker `succeeded` is normalized to tool-loop `completed`; Broker `failed` and `cancelled` remain failures; queued/leased/running states are normalized to `pending`. This prevents a still-running job from being treated as a completed tool action.
- Commits for this lifecycle fix: `80c36dee6573a14643eefb31645767eb2b28e610`, `9a7c6698a4ccd0da66b7cf60b2930508878b9768`, `7358aeb07b8321f714ba8b44769ea806016e9891`, `4fc0f3c7fa56c93b53c33e07a4004288acb7feec`, `ad5a6b05baff13fea9f010f8a19b6ef7e00ddfaa`.
- CI evidence before these commits: Tool Worker run `46871424540` passed all 8 jobs; Agent Core run `46871424586` had Gateway Tests and Unit Tests pass, while Mobile TypeScript Check was cancelled after newer commits superseded the run. The latest head has no reported combined status checks and no new workflow run was returned by the commit-run lookup; therefore the new lifecycle changes remain CI-unverified. Do not claim tests passed until a fresh workflow completes.
- The earlier CI run's Android APK artifact is not confirmed. No APK has been delivered. No physical Redmi 13C test, live provider configuration, private gateway deployment or private worker deployment has been performed.
- Next: restore/verify a fresh Agent Core workflow run for the latest branch head; inspect failures and fix them. Then add correlation checks from tool job ID/operation through the team task result/report, and test that late results cannot turn a cancelled team run into success. Keep all work on this branch.
- Overall engineering progress estimate remains approximately 84%; this is a planning estimate, not a verified completion percentage. Remaining major gates: deployed private gateway/worker, end-to-end agent communication and autonomous orchestration, Local AI device validation, physical Redmi 13C tests and final APK build/signing.


## Artifact lifecycle + retention maintenance batch — 2026-12-03
- Added a signed-owner mobile artifact delete action with an explicit destructive confirmation. The app removes the selected artifact from its local list only after the gateway confirms deletion. It refuses the action while its known broker history shows queued/leased/running work for the same artifact.
- Added the typed gateway `deleteOwnedArtifact` client. Both download and delete now require canonical UUID structure, not merely 36 hex/hyphen characters.
- Added a server-side `JobStore.has_active_artifact_job` query. The artifact DELETE route returns HTTP 409 while a job for the exact actor/workspace/artifact remains queued, leased or running; this check is authoritative even if mobile history is stale. The API still uses owner/workspace-scoped deletion and preserves a tombstone/audit record.
- Added gateway regression coverage for deletion blocked during an active broker job, deletion allowed after cancellation, repeat deletion idempotency, and cross-workspace isolation. Added agent-core client coverage for authenticated DELETE, endpoint path, canonical UUID rejection and response validation.
- Found and corrected an inaccurate UI status label: it no longer says deletion and retention are pending. The backend retention scheduler library already existed, but it was not runnable as a one-shot container. Added `main()` with bounded environment-controlled settings and compact JSON summary, plus a Compose `maintenance` profile service using the shared managed PostgreSQL/private object-storage credentials. It has no worker token and is not connected to specialist-worker network. Documented operator invocation:
  `docker compose -f compose.workers.yml --profile maintenance run --rm retention-scheduler`.
- Important production boundary: the Compose service is a one-shot runner, NOT an automatic cron. A trusted external scheduler/operator must invoke it and monitor exit status/deletion counts. Stronger secure deletion, off-host audit backups, monitoring and restore testing remain open.
- Added a unit test for retention CLI environment/configuration and output, plus isolated the artifact-delete gateway test's broker database path.
- CI still fails before workflow steps start. Latest run listing at checkpoint time showed Agent Core, Tool Worker and diagnostic runs completing as failures within seconds; prior job metadata showed runner_id 0, empty runner name, no steps/logs. This means none of these new tests, mobile typecheck, Compose validation or builds have executed. The repository concurrency cancellation issue has been fixed, but the remaining Actions dispatch failure is external to app test code and still requires account Actions usage/permissions or GitHub Support investigation.
- No local test runner, successful CI, APK build, deployment, signing or physical Redmi 13C test was available/performed. PR #1 remains Draft/Open/Unmerged and based on main; main was not modified.


## Latest verified recovery — 2026-12-03
- Real hosted-runner CI now runs steps; older "runner_id 0 / no steps" note above is historical, not current.
- Successful recent gates: Agent Core unit and gateway tests; Tool Worker broker suite (139 tests), worker suite, Android SDK image, reverse-engineering image, MobSF Compose and private gateway/worker Compose.
- Gitleaks surfaced only two generic-api-key false positives in test fixtures: deterministic proposal signing test secret and base64 WebAuthn challenge. Added explanatory same-line gitleaks:allow annotations; re-run required to verify scan clean. No actual credential has been identified from these findings.
- ARM64 APK build reached Gradle dependency resolution and failed due Maven Central HTTP 429 for gson:2.9.1. Updated workflow to enable Gradle dependency cache and retry only rate-limit failures up to three times (30/60-second waits). Must verify a fresh run; APK not yet built/verified.
- PR #1 remains Draft/Open/Unmerged, base main; main unchanged. Repository visibility remains Public until user manually switches it to Private after completion.


## Gateway resilience + successful ARM64 debug APK — 2026-12-03

- Verified completed Agent Core workflow run `47038585830` on commit `9674031aef0eded383230893b0c4cfea3a53a61f`: unit tests, gateway tests, mobile typecheck, Android JS bundle export, Expo native generation, ARM64 Gradle debug APK assembly, APK output verification and artifact upload all succeeded.
- Uploaded temporary GitHub Actions artifact `universal-ai-assistant-debug-apk`, artifact ID `15687928507`, size 63,110,088 bytes (about 60.2 MiB), SHA-256 `dd75b30ec6a6109b8cf2e4604bc00f41332cbf37704ed87a0729b862bb59c48c`. This is an unsigned debug CI artifact, not a signed production release. Artifact expires 2026-12-10.
- Verified Tool Worker run `47038585824`: all eight jobs succeeded (worker tests, broker tests, MobSF Compose, scanner image, Android SDK image, reverse-engineering image, private gateway Compose and private worker Compose). Runner diagnostic `47038585852` also succeeded.
- Added bounded request cancellation/timeouts to `packages/agent-core/src/gateway-client.ts`: 30-second default for ordinary requests, 120 seconds for model-driven agent run/proposal calls, and 20 seconds for owner unlock. The timeout covers response-body reading as well as the fetch; external owner cancellation is propagated and listeners/timers are cleaned up.
- Added regression tests for external cancellation and stalled-request timeout in `packages/agent-core/tests/gateway-client.test.mjs`.
- Corrected README, gateway README, roadmap and device-lock documentation to distinguish source implementation, CI debug APK success, and remaining physical-device/deployment/release gates.
- New feature-branch head: `80452118eb6a908d0b70ea5d71981c1b989d59a4`. Fresh Agent Core run `47043153950`, Tool Worker run `47043154135` and diagnostic run `47043153981` were triggered for the timeout/cancellation changes. At checkpoint time diagnostic passed; Agent Core and Tool Worker were still queued/running. The APK artifact above belongs to the earlier `9674031a` commit, so do not represent it as a build of the new head.
- PR #1 remains Draft/Open/Unmerged against `main`; no merge or change to `main`. No production gateway/provider/worker deployment, signing, live agent-to-worker execution or physical Redmi 13C test has been performed. Keep the repository visibility decision with the owner.


## Final integration pass — 2026-12-03
- Rechecked latest pre-integration CI head `0c6dea082ecc35709d04c3763fd12858f826267a`: Agent Core unit tests and gateway tests passed; Tool Worker all eight jobs passed; runner diagnostic passed. ARM64 Gradle debug APK build was still in progress at the last poll and no artifact had been uploaded for this head.
- Inspected the live team orchestration path: owner-authenticated team API, persistent run/event store, dependency-first handoffs, independent Skeptic review, cancellation relay to audited broker jobs, mobile polling/history and startup recovery for interrupted runs are present in source.
- Added a full-chain regression test that exercises all eight non-review agents (Mira, Scout, Echo, Verity, Atlas, Pixel, Forge and Sentinel) in dependency order and verifies the independent Skeptic receives all eight outputs before approving.
- Test commit: `12828de0adcfc66e0335ab9c14348c967d7c57c7`. Fresh CI is required for this commit; do not claim the new full-chain test has passed until the new run reports success.
- Remaining release blockers are external: configure and deploy the private HTTPS gateway, provider consent/credentials and private worker/broker infrastructure; validate live tool jobs and agent collaboration against that deployment; install and test on the Redmi 13C; then sign and prepare a release build. CI debug APK is not a production release.
- PR #1 remains Draft/Open/Unmerged against `main`; do not merge or modify `main` without explicit owner approval.


## Code-only completion batch — 2026-12-03
- Added `buildAdminPriorityPlan()`: an urgent `Admin/` task now follows all eight specialist agents in a dependency chain (Atlas → Mira → Scout → Echo → Verity → Pixel → Forge → Sentinel), then the separate Skeptic review. Mobile queued urgent tasks use this full plan; normal tasks retain the shorter workflow.
- Approval boundaries are embedded in the plan. Priority does not grant permission, preempt an already-running team, or authorize repository writes / external actions.
- Hardened durable team result semantics: `finish_run` now persists a failed terminal state and bounded report when any task did not complete, or the independent review failed / requested changes. Only all-complete runs with passed or explicitly not-required review become completed.
- Added tests for Admin eight-agent plan ordering and dependencies, unsafe task IDs, all-eight-agent handoff, full gateway route + independent Skeptic, and failed durable states for incomplete/rejected results.
- Code commits include `4120bdabe16cc3cff1ede11eafe2126e8a98820f`, `b90306a565fa61ef138da78294fdb46051bd21eb`, `4a4d0b4c5fc3bf5f0c37ecd1ed1e71faf4eeb8ed`, `5a89c8332a842879c654790709a8b3fbe93d02c7`, `b9382942fde2e941d6e60fe686c1d012bd3a3d6a`, `c06eff797f21a7ff1b202a9121d545aa5cf38106`, `12c9e8def553e5564bd91455e63070469932d3ce`. Documentation commits follow.
- CI on the earlier head `4a4d0b4c5fc3bf5f0c37ecd1ed1e71faf4eeb8ed`: Unit Tests passed; Gateway Tests and Mobile TypeScript/ARM64 APK job were still in progress; Tool Worker workflow pending; runner diagnostic passed. This does not verify the later commits listed above.
- Still outside code-only completion: configure/deploy private gateway, free-tier provider consent and credentials, private worker/broker infrastructure, live end-to-end execution, Redmi 13C installation/biometric testing, signing and final release. These are not silently marked complete.
- PR #1 remains Draft/Open/Unmerged, base `main`; no changes to `main`.


## Additional mobile correctness fix — 2026-12-03
- Chat messages now retain the identity of the specialist that actually produced each reply. Switching the selected agent no longer relabels earlier replies, and saving an approved agent lesson records the original responding agent rather than whichever agent is selected later.
- Agent identity metadata is kept in local UI state only; only the supported role/content chat contract is sent to the gateway.
- Commit: `7d22e5579892c915dc2a4b3309cc2ecce178643c`.
- CI for the later code-only batch is queued/running; the immediately preceding head `4b8bc9f2edc5d5e949c35ed9211016dae9640893` passed Agent Core unit tests and gateway tests, but its ARM64 APK job was still building. It does not include the final durable-state type hardening or this chat identity fix.


## Feature completion work — 2026-12-03 (not yet CI-verified)
- Added a dedicated owner/workspace-scoped SQLite conversation store and authenticated gateway routes for create/list/read/update/delete. Messages are capped at 24 per conversation, 12,000 characters per message, 60,000 characters total; history expires after 90 days and caps at 100 conversations per owner workspace.
- Connected mobile specialist chat to load/save/delete private conversations. Chat history is hidden when owner session locks; failed provider requests still attempt to preserve the submitted user message.
- Added owner-managed specialist configuration: enable/disable non-core agents, custom instructions up to 2,000 characters and provider preference ordering. Atlas and Skeptic cannot be disabled. Gateway execution enforces the saved config on subsequent requests.
- Added a persisted EN/বাংলা language switch and an initial translation dictionary for navigation and primary workflow labels. This is a first localization pass, not yet full translation of every screen, status, error or provider message.
- Added gateway compose database paths under the persistent /data volume and new store/API tests. These commits are source changes only until the current-head CI passes and the private gateway is deployed.
- Current latest code commit at time of checkpoint: 47bed2c31e1d01f1209f1fa02a4f02a4f8981b9b. No current-head CI result or new APK artifact is confirmed yet. Do not use historical APK artifacts as this build.
- Remaining code work: finish localization coverage, add provider setup/consent UX, complete remote worker lifecycle and live deployment integration, and review agent configuration UX. External requirements remain private gateway/provider/worker deployment, real device checks, signing and release.
- PR #1 remains Draft/Open/Unmerged against main; no merge or main changes.


## Follow-up integration checkpoint — 2026-12-03
- Latest code commit before this checkpoint: ec86981d2c662e3737c9149ea2928d93100e47e9.
- Added dedicated private SQLite persistence for specialist conversations, owner-scoped create/list/read/update/delete APIs, mobile history loading/deletion, and save-on-reply/failure. Storage path is /data/uaa-chat.sqlite3 on the persistent gateway-state volume.
- Added owner-scoped agent settings database and APIs. The owner can enable/disable non-core specialists, set custom instructions up to 2,000 characters and configure provider preference order. Atlas and Skeptic cannot be disabled; disabled specialists are rejected at actual execution. Mobile controls are in the Team tab.
- Added saved EN/বাংলা preference, Bengali default for new installs, and an expanding translation dictionary applied to navigation, primary home, personal, agent-management and developer/admin labels. This remains partial localization; dynamic statuses, errors and some screen copy still need translation.
- LocalAI runtime, model integrity/download, and typed Worker/Broker source integrations already exist in source; real Redmi device inference and private worker deployment remain unverified/external.
- Current CI run set from commit deaee34659092d386a785e386c956b21ccdc9578: Agent Core jobs are queued; Tool Worker and diagnostic jobs are pending. A newer source commit ec86981 may trigger a replacement run. No latest-head test result or APK artifact is confirmed.
- Current PR #1 remains Draft/Open/Unmerged, base main; do not merge. The GitHub API currently reports repository visibility as PUBLIC (private=false). Owner should switch it back to Private when ready; do not change visibility without explicit instruction.
- Still external: deploy private HTTPS gateway and worker/broker stack, provide/consent to server-side provider credentials, provision private persistent data volumes, validate live agent-to-worker calls, install and test on Redmi 13C, then sign and release. No production completion claim.
