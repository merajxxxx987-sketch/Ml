# Universal AI Assistant

Standalone Android-first assistant with nine coordinated specialist agents. This project is independent of SPIDER.

## Teams
- Personal Assistant: Mira, Scout, Echo, Verity
- AI Coding: Atlas (Admin/Lead), Pixel, Forge, Sentinel, Skeptic

## Implemented foundation
- Expo / React Native workspace with Home, Team, Tasks and Admin sections.
- Nine-agent directory and the preserved legacy command-name registry.
- `Admin/` urgent-priority parser with Atlas-first routing; it is not authentication or permission.
- AsyncStorage-backed local task queue (queued locally, not a live AI job runner).
- Dependency-aware orchestration: validates task IDs/references/cycles, orders prerequisites, blocks dependants after failure and isolates unrelated tasks.
- Shared policy helpers for owner approval and repository-relative path restrictions.
- Offline regression tests for command routing, orchestration failures and security policy.
- GitHub Actions workflow for agent-core tests and mobile TypeScript checking.

## Verification
The agent-core test suite was run locally with Node 22: **15/15 tests passed**. The separately extracted legacy Python suite also passed **22/22 offline tests**, and Python syntax compilation passed. GitHub Actions and mobile typecheck still need to complete on the branch. Expo launch, Android build and physical-device testing have not been verified.

## Not connected yet
AI providers, web/YouTube search, remote-agent execution, agent-to-agent review, persistent server history, widget sessions, file uploads, owner verification and real-time task updates still require a trusted backend and end-to-end tests. The orchestration runner is injected; no provider or AI execution is faked.

## Security
- Provider secrets must remain server-side.
- Never commit `.env`, API keys, signing keys or a personal `USER_PROFILE.md`.
- `Admin/` never grants permissions.
- Client-side policy helpers are not a substitute for backend authentication, owner checks, approval records, workspace isolation or symlink-safe path canonicalization.
- See [Security Model](docs/SECURITY_MODEL.md) and [Development Checklist](docs/DEVELOPMENT_CHECKLIST.md).

## Run mobile starter
```bash
cd apps/mobile
npm install
npm run typecheck
npm run test:commands
npx expo start
```

This is source code, not a verified APK. APK generation and real-device verification remain release steps.
