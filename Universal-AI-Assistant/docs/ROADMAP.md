# Roadmap

## Phase 0 — foundation
- [x] Confirm separate project and product rules.
- [x] Define nine-agent registry and responsibilities.
- [x] Preserve the legacy command-name registry.
- [x] Add mobile starter source and local task queue code.
- [x] Add `Admin/` urgent routing to Atlas; it is not authentication.
- [x] Prioritize urgent Admin tasks in the local queue.
- [x] Add dependency validation, topological ordering and safe failure propagation.
- [x] Add optional independent-review contract with reviewer identity checks; absent reviewer remains pending.
- [x] Add shared approval/path policy helpers; backend enforcement remains required.
- [x] Add regression coverage for all nine agents, all command modes, orchestration and security.
- [x] GitHub Actions: 26/26 agent-core tests passed.
- [x] GitHub Actions: mobile TypeScript check and Android JavaScript bundle export passed.
- [x] Review legacy Python runtime source; its 22 offline tests and syntax compilation pass in the expected directory layout.
- [ ] Migrate and harden legacy Python runtime before enabling any provider or repository-writing tool.

## Phase 1 — mobile MVP
- [ ] Install and run Expo app on a real Android device.
- [x] Generate and verify an ARM64 debug APK through GitHub Actions; upload temporary CI artifact (commit `9674031aef0eded383230893b0c4cfea3a53a61f`, about 60.2 MiB).
- [ ] Install APK and test on the Redmi 13C / Android 15, including fingerprint and device-credential fallback.
- [ ] Verify AsyncStorage persistence and malformed/corrupt local-history recovery.
- [ ] Main conversational chat and per-agent chat.
- [ ] Bangla/English switch and offline/error states.
- [ ] Live task activity after a real backend runner exists.

## Phase 2 — real AI and research
- [x] Implement signed single-owner sessions, owner-only privileged routes and Android device-lock authentication source.
  - Private domain, production secrets, persistent volume, deployed gateway and physical-device activation remain pending.
- [ ] Authenticated owner identity and scoped, expiring approval records.
- [ ] Integrate Gemini, Qwen, Groq and OpenRouter one at a time, free-first.
- [ ] Web search with citations, Wikipedia/SearXNG and YouTube search.
- [ ] Real delegation, independent proposals/reviews, rebuttals and Atlas synthesis.
- [ ] Usage limits, provider cooldowns, timeouts and safe fallback.
- [ ] Remote Agent create/update/delete/invite/pairing with authorization.
- [ ] Persistent conversations, agent memory and standing instructions.
- [ ] Widget chat/session and scoped file upload.
- [ ] Pending approval/draft system, audit history and realtime updates.

## Phase 3 — coding workspace
- [x] Define curated developer / reverse-engineering tool catalog and typed availability contract.
- [x] Add mobile Developer Tool Library screen with honest not-connected state.
- [x] Document isolated worker, installation plan, typed adapters and security boundaries.
- [ ] Provision isolated backend worker and install pinned JADX, APKTool, Android SDK/Platform Tools, Gradle, MobSF and development/security tools.
- [x] Implement authenticated typed tool-job API, tool probes, logs, artifacts, cancellation and approval enforcement in source; latest Tool Worker and gateway CI jobs passed on commit `9674031aef0eded383230893b0c4cfea3a53a61f`.
  - [ ] Deploy private worker/gateway and verify a real end-to-end job.
- [ ] Project templates and isolated file workspace.
- [ ] Authorized GitHub integration and repository-scoped permissions.
  - Fixed-repository bridge now has a persistent 24-hour proposal queue, app preview/approve/reject controls, owner-session enforcement and stale-file SHA protection. Agent model tool-calling into this queue and deployment are still pending CI.
- [ ] Isolated build/test jobs for Android, Expo, Kotlin, Flutter, Web and Python.
- [ ] Logs, artifacts, cancellation, rollback and review reports.

## Phase 4 — Android release
- [ ] Owner verification and privileged-action approval.
- [ ] App identity, icon, permissions, privacy disclosure and signing.
- [ ] Build APK/AAB.
- [ ] Install and test on a real Android device, including Android Back and offline behavior.
- [ ] Versioned release with known limitations.

Only mark an item complete after implementation and verification. Mocks and placeholders must be labeled.


## Final code-only integration batch — 2026-12-03
- [x] Route every urgent `Admin/` task through Atlas, Mira, Scout, Echo, Verity, Pixel, Forge and Sentinel in a bounded dependency chain; retain Skeptic as the independent reviewer.
- [x] Keep approval boundaries explicit in the Admin plan; urgency never grants permission to edit files or perform gated external actions.
- [x] Persist a team run as failed when any task is incomplete or independent review fails/requests changes; retain the bounded report for diagnosis.
- [x] Add unit and gateway-route regression coverage for the eight-specialist chain, independent Skeptic review and incomplete/rejected team outcomes.
- [ ] Await CI for the latest code batch. Source changes are committed, but these new tests are not marked verified until the current workflow succeeds.
- [ ] Remaining items requiring owner/deployment/device action stay open; see the deployment and Android release gates below.


## Persistent conversation integration — 2026-12-03
- [x] Add a private owner/workspace-scoped SQLite conversation store with bounded message counts and payload sizes, 90-day expiry, and a 100-conversation cap.
- [x] Add signed owner-session API routes to create, list, read, update and delete conversations.
- [x] Connect the mobile specialist chat to save and reload conversations; hide the history list when the owner session locks.
- [ ] Run the new store and gateway route tests in CI and verify migration/deployment on the private gateway.


## Agent management integration — 2026-12-03
- [x] Add owner/workspace-scoped specialist enablement, custom instructions and provider preference configuration.
- [x] Enforce disabled-agent settings and custom instructions in actual model execution; Atlas and Skeptic remain mandatory core agents.
- [x] Add mobile owner controls to load, edit and save specialist settings.
- [ ] Run the new agent configuration store and gateway route tests in CI; confirm the private gateway mounts the persistent `/data` volume.


## Localization and conversation controls — 2026-12-03
- [x] Add saved English/Bengali language preference and an initial primary-workflow translation dictionary.
- [x] Add create/load/delete controls for saved specialist conversations.
- [ ] Complete translation coverage across every screen, dynamic status, error and accessibility label.
- [ ] Verify all new chat/agent settings APIs on current-head CI and private deployment.


## Follow-up integration checkpoint — 2026-12-03
- [x] Add owner-scoped persistent specialist chat history with mobile load/save/delete controls.
- [x] Add owner-managed specialist enablement, custom instructions and provider preference ordering; enforce these settings in gateway execution.
- [x] Add a persisted Bengali/English switch, Bengali default and translations for primary workflow labels.
- [ ] Complete translation coverage across every screen and dynamic status/error message.
- [ ] Verify new chat/agent APIs and mobile UI on the latest code head in CI.
- [ ] Deploy gateway/providers/workers and validate a real agent-to-worker operation.


## Private project workspace foundation — 2026-12-03
- [x] Add reviewed starter templates for Python CLI, static web and Android Kotlin source projects.
- [x] Add private filesystem creation with bounded template files, restrictive permissions and no client-selected paths.
- [x] Add owner/workspace-scoped project metadata store and authenticated list/create/read/delete API routes.
- [x] Reject unreviewed template IDs, extra request fields, unsafe names and cross-owner/workspace access.
- [ ] Run the new project store and gateway route tests in current-head CI.
- [ ] Add mobile project workspace UI and connect project selection to agent runs.
- [ ] Migrate project metadata to managed Postgres and provision private persistent storage before production deployment.
- [ ] Connect project workspace to isolated worker execution; template creation alone does not enable builds or arbitrary file operations.
