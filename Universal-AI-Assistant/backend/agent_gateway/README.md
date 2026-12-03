# Agent Gateway

This is the server-side provider adapter for all nine agents. It reads the same canonical `packages/agent-core/agent-playbooks.json` file as the mobile app, injects the trusted system prompt on the server, and calls configured provider APIs.

## Supported provider adapters

- Gemini REST Interactions API (`/v1beta/interactions`, stateless with `store: false`) with `GEMINI_API_KEY` and `GEMINI_MODEL`.
- Qwen OpenAI-compatible Chat Completions with `QWEN_API_KEY`, `QWEN_MODEL` and a workspace-specific `QWEN_BASE_URL`. The API key must belong to the same region/workspace as the endpoint.
- Groq OpenAI-compatible Chat Completions with `GROQ_API_KEY` and `GROQ_MODEL`.
- OpenRouter Chat Completions with `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`.

Cost protection: `UAA_FREE_ONLY` defaults to `true`. In this mode the gateway only permits `gemini-3.8-flash`, which is listed on Google's current free tier; Qwen, Groq, OpenRouter and other Gemini models are refused even if keys are configured. If the free quota is exhausted, the gateway returns an error instead of silently switching to a potentially billable provider. Keep Google Cloud billing disabled for a strict zero-spend setup. This policy is based on provider-published free-tier terms, which can change. Do not set `UAA_FREE_ONLY=false` unless the owner explicitly accepts possible charges. Privacy protection: `UAA_ALLOW_FREE_TIER_DATA_SHARING` defaults to `false`, so Gemini is not called until the owner explicitly opts in. Google's free-tier pricing page states that submitted data may be used to improve its products; do not enable this for confidential source code, private APKs or sensitive user data unless that tradeoff is acceptable. Paid-tier data terms differ, but paid use is not enabled by default.

Provider/model identifiers and endpoints are server-controlled. The mobile request cannot submit an API key, arbitrary URL, custom system prompt, provider model, tool command or system message. Only temporary capacity failures (429, 5xx, network timeout) advance to the next configured provider; authentication and invalid-request failures do not.

## Required server environment

Copy `.env.example` into the hosting provider's secret/environment settings. Configure `UAA_SESSION_SIGNING_SECRET` with at least 32 random characters and set `UAA_ADMIN_UNLOCK_HASH` to an Argon2id hash generated on a trusted operator machine. No external identity provider, user account, registration or email login is required. The gateway itself verifies the single owner's unlock phrase and issues a short-lived owner session. Keep `UAA_ALLOW_LEGACY_GATEWAY_TOKEN=false`; the old shared token is supported only when explicitly enabled for isolated local development. Add provider keys only when needed and keep the free-only policy enabled.

Never commit actual keys, place them in `app.json`, Expo public variables, Android resources, or send them through chat.

## Android device-lock owner authentication (migration in progress)

The selected passwordless login is Android's own system authentication prompt: fingerprint or the device's existing PIN/pattern/password. The phone credential and biometric data never leave Android. The gateway now has P-256 public-key enrollment, single-use 120-second challenge verification, persistent device records, device revocation and a persistent per-client attempt limit. Device keys are stored in a private SQLite database at `UAA_DEVICE_LOCK_DB_PATH` (default `/data/uaa-device-lock.sqlite3`).

Owner-authenticated enrollment:
- `POST /v1/admin/device-lock/registration/challenge`
- `POST /v1/admin/device-lock/registration/verify`
- `GET /v1/admin/device-lock/devices`
- `DELETE /v1/admin/device-lock/devices/{device_id}`

Passwordless device unlock:
- `POST /v1/admin/device-lock/authentication/challenge`
- `POST /v1/admin/device-lock/authentication/verify`

The Android native Keystore + BiometricPrompt Expo module and mobile registration/unlock integration are implemented in source. The ARM64 debug APK has been generated successfully by GitHub Actions, but physical BiometricPrompt and device-credential fallback testing on the Redmi 13C / Android 15 is still pending. Keep the owner recovery command available until that end-to-end test passes. Legacy WebAuthn endpoints/dependency remain temporarily for rollback but must not be activated; do not configure RP IDs, Digital Asset Links or APK signing fingerprints. See `docs/ANDROID_DEVICE_LOCK_AUTH.md`.

## Private tool worker bridge

The owner-authenticated `GET /v1/tools/probe` endpoint calls only the fixed `UAA_WORKER_URL` from the private server environment and sends `UAA_WORKER_TOKEN` server-to-server. The URL must be HTTPS (local HTTP is allowed only for localhost development); the mobile client cannot supply a worker URL or token. The gateway filters the probe response to the known tool catalog and never returns the worker credential. A successful probe only reports executables present in the worker image; it does not prove that APK processing or a full job pipeline is deployed. The worker must remain private and should not be exposed directly to the public internet.

Configure `UAA_WORKER_URL` and `UAA_WORKER_TOKEN` only after deploying the worker on a private, authenticated network. The current free Render web tier cannot host a background worker; see [Hosting Decision](../../docs/HOSTING_DECISION.md).

## API

- `GET /health`: liveness only; reveals no provider configuration.
- `GET /v1/agents`: authenticated agent directory and boolean provider-configuration status.
- `POST /v1/agents/{agent_id}/run`: authenticated provider execution.

`POST /v1/admin/unlock` verifies the one-time owner command. Protected `/v1/*` routes then require the gateway-issued short-lived bearer session. The only accepted principal is the fixed owner identity (`owner` / `personal` / `owner`); there are no other user accounts or workspace switching. The unlock phrase and hash are never included in the APK. The app keeps the session token in memory only and requires a new unlock after restart. The gateway records each issued session in a private persistent SQLite registry at `UAA_SESSION_DB_PATH`; protected requests reject unknown, expired or revoked session IDs, and `POST /v1/admin/session/logout` revokes the current token server-side. The endpoint applies a five-attempt/15-minute per-process throttle; production must additionally enforce edge rate limiting.

## Local run

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export UAA_SESSION_SIGNING_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export UAA_ADMIN_UNLOCK_HASH="$(python -c 'from argon2 import PasswordHasher; import getpass; print(PasswordHasher().hash(getpass.getpass()))')"
uvicorn app:app --host 127.0.0.1 --port 8080
```

The service is not deployed or exposed publicly by this repository change. Live calls require real server-side keys and a private host.


## Single-owner private unlock (no user accounts)
This app is a private, single-owner tool. It does not provide public registration or multi-user login. The mobile app must never contain the unlock phrase or its hash. The owner types the command in the Admin screen; the client sends it once over HTTPS to `POST /v1/admin/unlock`. The gateway verifies it against `UAA_ADMIN_UNLOCK_HASH`, an Argon2id hash held only in the private deployment secret store, and returns a short-lived (maximum one hour) owner session token. The phrase is not written to app storage, chat history, logs or the repository. The app should keep the session token in memory only and require a fresh unlock after app restart. Protected routes accept only the fixed owner identity (`sub=owner`, `workspace_id=personal`, `role=owner`); no account creation, user directory or workspace switching exists.

Set `UAA_ADMIN_UNLOCK_HASH` out of band using an Argon2id hash generated on a trusted operator machine. Never commit the plaintext phrase or the generated hash. Configure `UAA_SESSION_SIGNING_SECRET` independently with at least 32 random bytes. The endpoint has a per-process five-attempt/15-minute throttle; a hosted deployment must additionally enforce rate limiting at its trusted edge because multiple app processes do not share the in-memory counter. Only deploy behind HTTPS. The literal owner phrase is intentionally not documented here.


## Private GitHub build bridge
The gateway exposes owner-authenticated endpoints for repository status, bounded source-tree listing, text-file reads, GitHub Actions build dispatch/status, and a persistent source-change approval queue. The bridge is pinned to the private repository `merajxxxx987-sketch/Ml` and feature branch `work/universal-ai-assistant-foundation`; it cannot write to `main`, access files outside `Universal-AI-Assistant/`, or read/write hidden paths, credentials, private profiles, signing keys, APKs or other binary artifacts. A text write request (PUT `/v1/github/file`) creates a pending proposal instead of committing. The owner can list and preview proposals, then explicitly approve or reject them. Approvals re-check the file's base blob SHA and use GitHub's expected-SHA write guard to avoid overwriting newer changes. Proposals are capped at 64 KB, expire after 24 hours and are stored in a private SQLite database at `UAA_GITHUB_PROPOSALS_DB_PATH` (default `/data/uaa-github-proposals.sqlite3`). Build dispatch remains a separate explicit owner action and uses only the existing `universal-ai-assistant.yml` workflow. The bridge never accepts an arbitrary repository, branch, workflow, shell command or external URL.

To activate this for the app, configure `UAA_GITHUB_TOKEN` in the private gateway secret store. Prefer a GitHub App installation token; a fine-grained PAT is an alternative. Grant only this repository, Contents read/write and Actions read/write. The token is never returned to the mobile client. Without this server-side token the bridge returns a clear not-configured response. The ChatGPT GitHub connector connection is separate and cannot be reused by the mobile APK.


The owner approval queue endpoints are:
- `GET /v1/github/proposals` — list recent proposals and their states.
- `GET /v1/github/proposals/{proposal_id}` — preview the complete proposed text.
- `POST /v1/github/proposals/{proposal_id}/approve` — revalidate the base file and commit to the fixed feature branch.
- `POST /v1/github/proposals/{proposal_id}/reject` — reject without changing GitHub.
- All proposal and GitHub control endpoints require a signed owner session; the legacy shared development token is not sufficient.
- The app Tools tab contains a proposal preview and approve/reject queue. Agent provider tool-calling is still a separate integration task; agents cannot yet autonomously create proposals from a model response.


## Agent tool calls and approved-artifact binding
- Agent responses use a strict JSON envelope: either a final text response or a pathless typed tool call containing only an allowlisted operation. Model-generated paths, job IDs, URLs, shell commands and arbitrary arguments are rejected.
- The mobile request may attach an artifact ID, but the gateway verifies it against the signed owner and exact workspace and requires scanner status approved before provider execution.
- The gateway injects only the artifact type into the agent's trusted prompt. User filenames and file contents remain untrusted data and are not copied into the system prompt.
- Each tool call is authorized against the agent's canonical playbook and artifact kind, then creates an idempotent durable JobStore record with the immutable artifact SHA-256. The private consumer stages and re-hashes the exact approved bytes before invoking a typed specialist worker.
- The agent waits for the configured bounded period (UAA_AGENT_TOOL_WAIT_SECONDS, default 15 seconds, maximum 900). If the worker has not completed, the agent reports the job as queued/leased/running; the owner can monitor or cancel it in Admin. No direct model-to-worker HTTP dispatch remains enabled.
- The retired /v1/tools/dispatch endpoint returns HTTP 410. Agent tool cancellation now changes the durable broker state; the consumer observes cancellation and relays it to the correct general, reverse-engineering or security worker.
- This path is implemented in source only. The gateway, broker consumer and specialist workers must share the configured private database/artifact storage and private HTTPS network before a tool call can execute live.


## Coordinated agent team API
- Added owner-authenticated `POST /v1/teams/run` for a bounded team of up to eight specialist agents.
- Team plans validate agent IDs, task IDs, duplicate/unknown dependencies, dependency cycles, task bounds and the independent-review rule before any provider call.
- Tasks execute dependency-first. Completed prerequisite findings are handed to dependent agents as bounded, explicitly untrusted data; failed prerequisites block dependent tasks while unrelated tasks continue.
- When requested (default), a separate Skeptic agent reviews the completed team output. Skeptic cannot be assigned as a worker in a plan that requires independent review. Invalid reviewer JSON fails closed.
- Each member still uses the existing server-side provider policy, signed owner principal, canonical playbook, and existing artifact/tool allowlists. No provider credential, tool path, shell command or arbitrary URL is accepted by the team request.
- Added unit tests for dependency handoffs, failure/blocking behavior, invalid/cyclic plans, independent review and mismatched agent results, plus API tests for signed-owner enforcement and route behavior.
- This is code implementation only: no live provider call or deployed gateway is claimed. Free-only provider policy remains enabled by default; provider keys are not added.


The mobile-safe `@uaa/agent-core` gateway client now exposes `runRemoteTeam()` with local request validation and a typed team report. It sends only the signed owner session, task plan, optional approved artifact ID and bounded generation settings; it never accepts provider credentials, arbitrary endpoints or tool paths. The UI has not yet been wired to this method.


The mobile Team tab now offers a bounded Research workflow (Scout → Verity → Echo) and Engineering workflow (Atlas → Pixel → Forge → Sentinel), followed by independent Skeptic review. The screen clearly states that this coordination does not yet edit GitHub files or execute code changes. Team goals/results are kept in memory only and are cleared, with the in-flight request aborted, when the owner session locks.


## AI-generated GitHub proposals (owner review required)
- `POST /v1/agents/{atlas|forge|sentinel}/propose` accepts a signed owner session, a bounded goal and one project-relative file path.
- The gateway reads only that file, bounds its context, asks the selected engineering agent for a strict JSON replacement, verifies the returned path exactly matches the owner-selected path, enforces a 20 KB generated-file limit (the proposal store itself supports up to 64 KB) and delegates secret-pattern checks to the proposal store.
- The result is stored as a pending proposal (20 KB generated replacement limit). This endpoint never commits. The owner must inspect the full proposal and explicitly approve it in the Tools tab; approval is still restricted to the configured feature branch and uses the captured base SHA to reject stale edits.
- Other agents cannot create repository proposals. No arbitrary paths, URLs, shell commands, provider keys or client-supplied file content are accepted.
- The mobile Tools tab now includes an agent selector, target path, goal and proposal-generation action. It refreshes the approval queue and opens the full preview. Approve/reject remain separate explicit owner actions.
- Automated route/client tests are included in the Agent Core gateway test suite; the latest verified run on commit `9674031aef0eded383230893b0c4cfea3a53a61f` passed. Subsequent gateway-client timeout/cancellation changes are awaiting their own CI verification.


## Persistent coordinated team runs
- `POST /v1/teams/run` validates and enqueues a bounded team plan, returning a private `runId` with HTTP 202.
- `GET /v1/teams/{run_id}` returns owner/workspace-scoped run status, current task, final report and sanitized failure code.
- `GET /v1/teams/{run_id}/events` returns bounded lifecycle/progress events.
- `POST /v1/teams/{run_id}/cancel` requests cancellation and cancels the in-process provider task. The mobile client polls status and automatically requests server cancellation if the owner locks or presses Cancel. At most two runs may be active per owner/workspace; terminal history older than 30 days is pruned when a new run is created.
- Run metadata and final team reports are stored in a private SQLite database at `UAA_TEAM_RUN_DB_PATH` (default `/data/uaa-team-runs.sqlite3`); the path must be mounted on a private persistent volume. Prompts and provider credentials are not stored in this database. The report contains agent output, so treat the database as private owner data.
- Current executor is intentionally single-process and single-replica. On gateway startup, unfinished runs are marked `interrupted`; they are not silently replayed. This is persisted run history and cooperative cancellation, not yet a distributed Postgres-backed worker/lease queue. Do not scale the gateway horizontally until that executor is replaced.
- If a cancellation occurs during an active provider/tool call, cancellation is best-effort at the async task boundary; any already-started external worker operation must still be monitored/cancelled through the existing broker. A cancelled HTTP client alone is not proof that remote work stopped.
- CI tests cover status persistence, owner scoping, progress events, restart interruption and cancellation. The Agent Core gateway test job passed on commit `9674031aef0eded383230893b0c4cfea3a53a61f`; later source changes require a fresh run.


## Private gateway deployment template
`compose.gateway.yml` builds the gateway and attaches it to three separate networks: the trusted HTTPS reverse-proxy ingress, the internal worker network, and the broker/database/object-storage egress network. It publishes no host ports, keeps worker APIs off the ingress network, mounts the same named worker workspace and broker data volumes as the consumer, and mounts the worker CA read-only. The gateway has read-only root, dropped capabilities, no-new-privileges, resource limits and a persistent private team-run volume.

Operator sequence (not executed by this repository change):
1. Copy `.env.example` to `.env` in this directory and fill secrets directly in the deployment host's secret store. Do not commit `.env`.
2. Create the reverse-proxy network and gateway state volume: `docker network create uaa-gateway-ingress` and `docker volume create uaa-gateway-state`.
3. From `backend/broker`, run the worker stack with the same private environment file, e.g. `docker compose --env-file ../agent_gateway/.env -f compose.workers.yml up -d --build`. The external Trivy cache must be preloaded and the internal CA/certificates provisioned first.
4. From `backend/agent_gateway`, run `docker compose -f compose.gateway.yml up -d --build`.
5. Attach a trusted HTTPS reverse proxy to `uaa-gateway-ingress` and route to `gateway:8080`. Do not attach that proxy to `uaa-worker-private` or `uaa-broker-egress`; do not publish worker ports.
6. Keep one gateway replica/process. The current team executor uses local SQLite/in-process tasks; unfinished runs are marked interrupted on restart.

This is a deployment template only. It does not create cloud accounts, provision PostgreSQL/S3, generate CA material, set DNS, or deploy services. The shared PostgreSQL URL, private object storage, worker tokens, TLS CA/certificates, GitHub credential, owner unlock hash and session signing secret must be configured by the operator. Free-tier Gemini remains disabled unless `UAA_ALLOW_FREE_TIER_DATA_SHARING=true` is explicitly set.
