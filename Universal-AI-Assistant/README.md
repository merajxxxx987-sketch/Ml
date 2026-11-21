# Universal AI Assistant

Standalone Android-first assistant with nine coordinated specialist agents. This project is independent of SPIDER.

## Teams
- Personal Assistant: Mira, Scout, Echo, Verity
- AI Coding: Atlas (Admin/Lead), Pixel, Forge, Sentinel, Skeptic

## Current foundation
- Expo / React Native mobile workspace with Home, Team, Tasks and Admin sections.
- Nine-agent directory with distinct roles.
- Admin/ command parser: urgent priority and Atlas-first routing.
- Local task queue persistence using AsyncStorage.
- Earlier Universal Agent source archive is retained in the repository for recovery.
- Admin preview keeps privileged controls locked; Admin/ is not an authentication token.

## Not yet live
AI providers, web search, YouTube search, remote-agent execution, widget sessions, file uploads, approvals and real agent-to-agent execution require a secure backend and end-to-end verification. Local queued tasks are not started AI jobs.

Provider secrets must remain server-side. Never commit .env, API keys or a personal USER_PROFILE.md.

## Run mobile starter
```bash
cd apps/mobile
npm install
npm run typecheck
npx expo start
```

This is source code, not a verified APK. APK generation and real-device verification remain release steps.
