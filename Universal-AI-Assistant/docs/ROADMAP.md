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
- [ ] Build and test an Android APK.
- [ ] Verify AsyncStorage persistence and malformed/corrupt local-history recovery.
- [ ] Main conversational chat and per-agent chat.
- [ ] Bangla/English switch and offline/error states.
- [ ] Live task activity after a real backend runner exists.

## Phase 2 — real AI and research
- [ ] Secure backend API, session authentication and secret management.
  - Source now includes signed single-owner sessions, passwordless passkeys and owner-only privileged routes; domain, secrets, persistent volume and physical-device activation remain pending.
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
- [ ] Implement authenticated typed tool-job API, tool probes, logs, artifacts, cancellation and approval enforcement.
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
