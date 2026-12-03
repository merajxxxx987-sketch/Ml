# Universal AI Assistant

Standalone Android-first assistant with nine coordinated specialist agents. This project is independent of SPIDER.

## Local-first and optional cloud
See [Local-first execution and optional cloud upgrade](docs/LOCAL_FIRST_ARCHITECTURE.md). Local inference is the default; cloud execution requires explicit owner consent, configured credentials and a reachable private gateway.

## Teams
- Personal Assistant: Mira, Scout, Echo, Verity
- AI Coding: Atlas (Admin/Lead), Pixel, Forge, Sentinel, Skeptic

## Implemented foundation
- Expo / React Native workspace with Home, Team, Tasks, Admin and a Developer Tool Library screen; the Team tab now has a signed-session specialist chat for all nine agents and can bind a selected approved artifact to the request.
- Curated tool catalog for JADX, APKTool, Android SDK/Gradle, ADB/Logcat, MobSF, Semgrep, Gitleaks, Trivy, Git, Python, Node.js, JDK and Maestro; catalog entries are not proof of installation or execution.
- Internal Python/FastAPI tool-worker foundation with authenticated probes, APK metadata inspection, and typed JADX/APKTool operations.
- Separate Android SDK/Gradle, reverse-engineering and security-scanner Docker image definitions; specialist images have not yet been built or deployed.
- Tool execution uses typed operations; no arbitrary LLM-generated shell commands are permitted.
- Nine-agent directory and the preserved legacy command-name registry; all nine share one canonical playbook JSON consumed by both the mobile app and backend.
- `Admin/` urgent-priority parser with Atlas-first routing; it is not authentication or permission.
- AsyncStorage-backed local task queue. Urgent Admin tasks are listed ahead of normal tasks.
- Dependency-aware orchestration: validates agent assignments, task sizes, references and cycles; orders prerequisites; blocks dependants after failure; isolates unrelated tasks.
- Optional independent-review contract. Required review stays pending until a separate reviewer is configured; reviewer identity is checked.
- Shared policy helpers for owner approval and repository-relative path restrictions, including credential/profile path blocks.
- Authenticated FastAPI agent gateway source for Gemini, Qwen, Groq and OpenRouter, with server-injected per-agent instructions, bounded requests, private server-side credentials and transient-only provider fallback.
- Provider quota reset tracking: reads provider-declared Retry-After / reset metadata after HTTP 429, exposes an owner-authenticated status endpoint, and displays exact known reset timestamps in Bangladesh time; never guesses missing reset times. The phone caches the last report locally, while authoritative server status is currently in gateway memory only.
- The existing WebAuthn passkey implementation is retained temporarily only as legacy source; do not configure or activate it. The approved replacement is Android system device-lock authentication (fingerprint or PIN/pattern/password) backed by a non-exportable Android Keystore signing key. See [Android Device-Lock Auth](docs/ANDROID_DEVICE_LOCK_AUTH.md).
- Mobile-safe gateway client contract requiring a short-lived signed session; it never accepts or ships provider keys.
- Owner-reviewed GitHub source changes: proposals are stored privately for 24 hours, shown in the Tools tab for preview, and require an explicit owner approval before a fixed-feature-branch commit; stale file changes fail closed.
- Remote orchestration adapter that runs assigned agents through the gateway and sends completed results to a distinct Skeptic reviewer when independent review is required.
- Model tool calls are pathless: the gateway binds them to a signed owner's exact scanner-approved artifact, verifies the agent playbook allowlist, creates idempotent durable broker jobs, and returns only bounded structured results. The old direct worker dispatch endpoint is retired; cancellation now marks the broker job for the private consumer to relay. Live Gemini and OpenAI-compatible provider adapters are implemented with bounded responses, no redirects/proxy inheritance, and provider-supplied rate-limit reset parsing.
- Regression tests for command routing, all nine agents, orchestration/review lifecycle, gateway authentication, provider routing and security policy.
- GitHub Actions checks for agent-core tests, mobile TypeScript and Android JavaScript bundle export.

## Verification
A prior Agent Core run passed **26/26 agent-core tests**, mobile TypeScript typecheck and Android JavaScript bundle export. That run predates the latest passkey additions and does not verify the current branch head. Current passkey code and Android APK build must pass a fresh workflow before release; no current-head APK or physical-device installation is verified.

The separately extracted legacy Python suite also passed **22/22 offline tests**, and Python syntax compilation passed. Its source remains under review and is not yet migrated or enabled.

Legacy passkey storage received strict Base64URL decoding, a database-level five-credential cap and serialized enrollment, but it is not the selected login path. Android device-lock backend routes, persistent P-256 challenge verification, native Keystore/BiometricPrompt module and mobile Admin UI are now implemented in source; latest CI, APK build and Redmi 13C physical-device testing remain.

## Not connected yet
The agent gateway and provider adapters now exist in source, but they are **not deployed** and no real provider API keys or private host are configured. The app has a signed-session client contract and passkey UI/source, but passkeys remain inactive until a stable HTTPS gateway domain is selected, the Android Digital Asset Links `assetlinks.json` is hosted with the final APK signing fingerprint, and the gateway is deployed with a persistent private `/data` volume. The original Admin command remains the recovery fallback. Therefore no agent is marked active and tasks remain local. Scout/Verity web and YouTube connectors, agent-to-GitHub proposal creation from model tool calls, persistent chat history and production real-time task updates still require integration. Broker-backed agent tool dispatch and cancellation are implemented in source, but the durable consumer and specialist workers are not deployed; therefore AI tool jobs cannot execute live yet. Never embed the private development gateway token in the APK.

## Security
- Provider secrets must remain server-side.
- Never commit `.env`, API keys, signing keys or a personal `USER_PROFILE.md`.
- `Admin/` never grants permissions.
- Client-side policy helpers are not a substitute for backend authentication, owner checks, approval records, workspace isolation or symlink-safe path canonicalization.
- See [Security Model](docs/SECURITY_MODEL.md), [Legacy Runtime Review](UNIVERSAL_AGENT/LEGACY_RUNTIME_REVIEW.md) and [Development Checklist](docs/DEVELOPMENT_CHECKLIST.md).

## Run workspace locally
```bash
cd Universal-AI-Assistant
npm install
npm test
npm run typecheck:mobile
npm --workspace universal-ai-assistant-mobile run start
```

The private agent gateway can be run separately from `backend/agent_gateway`; see its README. A local development gateway token is not suitable for an APK or public deployment.

GitHub Actions has successfully generated and verified an ARM64 debug APK for commit `9674031aef0eded383230893b0c4cfea3a53a61f` and uploaded it as the `universal-ai-assistant-debug-apk` artifact (about 60.2 MiB; temporary CI artifact). This is not a signed production release. Installation and fingerprint/PIN-pattern fallback testing on the Redmi 13C, private gateway/worker deployment and live provider execution remain release gates.


## Owner artifact workspace
- The mobile Admin screen can select APK and source ZIP files through Android's document picker, upload them into private quarantine, request trusted scanning, create typed broker jobs, refresh/cancel jobs and review owner-scoped artifact/job history.
- APK scanning requires the configured MobSF verdict policy. Source ZIP scanning requires Semgrep, redacted Gitleaks, Trivy and an explicit `SOURCE_VERDICT_POLICY` module:function. No finding score is interpreted as approval automatically.
- Artifact and job history endpoints are restricted to the signed owner and exact workspace. Mobile never receives object-storage paths, worker URLs or worker credentials.
- Owner artifact revocation is exposed through the signed gateway and mobile Admin UI; deletion is blocked while the same workspace has queued/leased/running jobs. Expired artifacts can be removed by the bounded one-shot Compose maintenance runner; an external trusted scheduler still must invoke it.


## Coordinated team execution and proposal workflow
- The Team tab supports dependency-ordered Research and Engineering plans, peer handoffs and a separate Skeptic review.
- Team runs now return a run ID, persist owner/workspace-scoped status and final results in a private SQLite database, expose recent task progress events, support owner cancellation and show saved run history.
- Unfinished runs are marked interrupted on gateway restart rather than silently replayed. Current executor requires one gateway process/replica and a persistent private `/data` volume; it is not yet a distributed Postgres worker queue.
- Atlas, Forge and Sentinel can draft one complete file change through the private gateway. The draft is stored as a pending proposal and requires full preview plus explicit owner approval before any feature-branch commit.
- These code paths are not considered live until a free-tier provider credential is configured server-side, the gateway and worker are deployed, CI executes successfully, and the Android app is physically tested.


## Deployment boundary
- Private gateway and worker Compose templates now define ingress/private-worker/broker-egress network separation, persistent data mounts and container hardening. They are templates only; no services, cloud database, object bucket, DNS or TLS CA have been provisioned.
- The gateway currently runs one in-process team executor backed by private SQLite. Do not scale it horizontally; active runs are marked interrupted on restart.
- Gemini free-tier execution is privacy-gated and remains disabled until the owner explicitly accepts the provider's free-tier data-sharing terms.


## Admin priority orchestration
- An urgent local task created with `Admin/` now runs a dependency-ordered specialist chain: Atlas → Mira → Scout → Echo → Verity → Pixel → Forge → Sentinel, followed by the separate Skeptic review.
- Every stage receives the preceding specialist's bounded result as untrusted handoff data. Failed stages block dependent stages; the independent reviewer is not assigned as a normal task.
- `Admin/` priority affects the local task queue ordering and selects the full specialist chain. It does not preempt an already-running team, bypass owner approval, or authorize repository writes or external actions.
- Durable team history now marks the run failed, while retaining its bounded report, if a task is incomplete or the independent review is failed / changes-requested. Only a complete run with a passed or explicitly not-required review is marked completed.


## Owner-scoped persistent chat history
- Specialist chat conversations are stored in a dedicated private SQLite database under the gateway's persistent `/data` volume (configurable with `UAA_CHAT_DB_PATH`).
- Every read, update and delete is scoped to the signed owner subject and workspace; the mobile UI hides history on lock.
- Messages are bounded to 24 entries / 60,000 characters per conversation, each message is capped at 12,000 characters, and inactive history expires after 90 days. A maximum of 100 conversations is retained per owner workspace.
- Conversation content is private user data: deploy only on a private persistent volume with access controls and backups. Do not place this database in public artifacts or logs.


## Owner-managed agent controls
- The signed owner can enable/disable non-core specialists and save per-agent instructions (up to 2,000 characters) plus a bounded provider preference order.
- Atlas and Skeptic remain always enabled because the coordinator and independent-review guarantees depend on them.
- Configuration is stored in a dedicated owner/workspace-scoped SQLite database under the private gateway `/data` volume and is applied to the next agent run. Custom instructions are treated as user-level preferences below safety and privacy rules.


## Mobile localization status
- The app now stores the owner's English/Bengali language selection, defaults new installs to Bengali, and translates navigation plus primary home, personal, agent-management and developer/admin labels. Remaining dynamic provider/status messages, some screen copy and accessibility labels still need full localization; this is not yet a complete bilingual release.


## Private project workspaces
- The signed owner gateway exposes a curated starter-template catalog for Python CLI, static web and Android Kotlin source projects.
- Project creation writes only reviewed template files beneath a private `UAA_PROJECT_ROOT`, with restrictive directory/file permissions and no client-supplied paths or shell commands.
- Project metadata and ownership are stored in a private `UAA_PROJECT_DB_PATH` SQLite database; list/read/delete operations are scoped to the signed owner and workspace.
- The Android Kotlin template is source-only. No project build, arbitrary file editing, GitHub sync or live worker execution is implied; those require the isolated worker and later UI integration.
- Set `UAA_PROJECT_DB_PATH` and `UAA_PROJECT_ROOT` on a persistent private volume before deployment. These stores are not migrated to Postgres yet.
