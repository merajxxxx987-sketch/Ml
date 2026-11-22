# Universal AI Assistant

Standalone Android-first assistant with nine coordinated specialist agents. This project is independent of SPIDER.

## Teams
- Personal Assistant: Mira, Scout, Echo, Verity
- AI Coding: Atlas (Admin/Lead), Pixel, Forge, Sentinel, Skeptic

## Implemented foundation
- Expo / React Native workspace with Home, Team, Tasks, Admin and a Developer Tool Library screen.
- Curated tool catalog for JADX, APKTool, Android SDK/Gradle, ADB/Logcat, MobSF, Semgrep, Gitleaks, Trivy, Git, Python, Node.js, JDK and Maestro; catalog entries are not proof of installation or execution.
- Internal Python/FastAPI tool-worker foundation with authenticated probes, APK metadata inspection, and typed JADX/APKTool operations.
- Separate Android SDK/Gradle, reverse-engineering and security-scanner Docker image definitions; specialist images have not yet been built or deployed.
- Tool execution uses typed operations; no arbitrary LLM-generated shell commands are permitted.
- Nine-agent directory and the preserved legacy command-name registry.
- `Admin/` urgent-priority parser with Atlas-first routing; it is not authentication or permission.
- AsyncStorage-backed local task queue. Urgent Admin tasks are listed ahead of normal tasks.
- Dependency-aware orchestration: validates agent assignments, task sizes, references and cycles; orders prerequisites; blocks dependants after failure; isolates unrelated tasks.
- Optional independent-review contract. Required review stays pending until a separate reviewer is configured; reviewer identity is checked.
- Shared policy helpers for owner approval and repository-relative path restrictions, including credential/profile path blocks.
- Regression tests for command routing, all nine agents, orchestration/review lifecycle and security policy.
- GitHub Actions checks for agent-core tests, mobile TypeScript and Android JavaScript bundle export.

## Verification
Latest GitHub Actions run: **26/26 agent-core tests passed**, mobile dependency installation succeeded, TypeScript typecheck passed, and the Android JavaScript bundle export passed. This verifies the JS bundle, not a signed APK or a physical-device installation.

The separately extracted legacy Python suite also passed **22/22 offline tests**, and Python syntax compilation passed. Its source remains under review and is not yet migrated or enabled.

## Not connected yet
The worker and specialist images are source definitions only until CI/build and runtime smoke tests pass. No backend host, public API gateway, job broker, upload pipeline or mobile connection exists. Do not place worker credentials in the app. AI providers, web/YouTube search, remote-agent execution, persistent server history, widget sessions, file uploads, owner verification and real-time task updates still require a trusted backend and end-to-end tests. The orchestration runner is injected; no provider or AI execution is faked.

## Security
- Provider secrets must remain server-side.
- Never commit `.env`, API keys, signing keys or a personal `USER_PROFILE.md`.
- `Admin/` never grants permissions.
- Client-side policy helpers are not a substitute for backend authentication, owner checks, approval records, workspace isolation or symlink-safe path canonicalization.
- See [Security Model](docs/SECURITY_MODEL.md), [Legacy Runtime Review](UNIVERSAL_AGENT/LEGACY_RUNTIME_REVIEW.md) and [Development Checklist](docs/DEVELOPMENT_CHECKLIST.md).

## Run mobile starter
```bash
cd apps/mobile
npm install
npm run typecheck
npm run test:commands
npx expo start
```

This is source code, not a verified APK. APK generation and real-device verification remain release steps.
