# Roadmap

## Phase 0 — foundation
- [x] Confirm separate project and product rules.
- [x] Define nine-agent registry and responsibilities.
- [x] Preserve the legacy command-name registry.
- [x] Add mobile starter source and local task queue code.
- [x] Add `Admin/` urgent routing to Atlas; it is not authentication.
- [x] Add dependency validation, topological ordering and safe failure propagation (15 local tests pass across core modules).
- [x] Add shared approval/path policy helpers (backend enforcement still required).
- [x] Review legacy Python runtime source and document security gaps; its 22 offline tests and syntax compilation pass in the expected directory layout.
- [x] Add GitHub Actions workflow for tests and mobile typecheck.
- [ ] Migrate and harden legacy Python runtime before enabling any provider or repository-writing tool.
- [ ] Confirm branch CI passes and complete Expo typecheck in CI.
- [ ] Install/run Expo and build Android APK in a real environment.

## Phase 1 — mobile MVP
- [ ] Verify Home, Team Directory, task queue and Admin read-only preview on Android.
- [ ] Verify AsyncStorage persistence and malformed/corrupt local-history recovery.
- [ ] Main conversational chat and per-agent chat.
- [ ] Bangla/English switch and offline/error states.
- [ ] Live task activity after a real backend runner exists.

## Phase 2 — real AI and research
- [ ] Secure backend API, session authentication and secret management.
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
- [ ] Project templates and isolated file workspace.
- [ ] Authorized GitHub integration and repository-scoped permissions.
- [ ] Isolated build/test jobs for Android, Expo, Kotlin, Flutter, Web and Python.
- [ ] Logs, artifacts, cancellation, rollback and review reports.

## Phase 4 — Android release
- [ ] Owner verification and privileged-action approval.
- [ ] App identity, icon, permissions, privacy disclosure and signing.
- [ ] Build APK/AAB.
- [ ] Install and test on a real Android device, including Android Back and offline behavior.
- [ ] Versioned release with known limitations.

Only mark an item complete after implementation and verification. Mocks and placeholders must be labeled.
