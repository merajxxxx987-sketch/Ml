# Universal AI Assistant

Standalone Android-first assistant with nine coordinated specialist agents. This project is independent of SPIDER.

## Teams
- Personal Assistant: Mira, Scout, Echo, Verity
- AI Coding: Atlas (Admin/Lead), Pixel, Forge, Sentinel, Skeptic

## Foundation code committed
- Expo / React Native workspace with Home, Team, Tasks and Admin sections.
- Nine-agent directory with distinct roles.
- Admin/ parser with urgent priority and Atlas-first routing.
- AsyncStorage-backed local task queue code.
- Admin preview keeps privileged controls locked; Admin/ is not an authentication token.
- Earlier Universal Agent archive is retained for careful recovery.

## Verification status
Five offline command-parser tests pass. The mobile dependencies could not be installed in this run, so app typecheck, Expo launch, Android build and device verification are still pending. The local queue is not a live AI task runner.

AI providers, web search, YouTube search, remote-agent execution, widget sessions, file uploads, approvals and real agent-to-agent execution require a secure backend and end-to-end verification.

Provider secrets must remain server-side. Never commit .env, API keys or a personal USER_PROFILE.md.

## Run mobile starter
```bash
cd apps/mobile
npm install
npm run typecheck
npm run test:commands
npx expo start
```

This is source code, not a verified APK. APK generation and real-device verification remain release steps.
