# Development and release checklist

## Before every change
- Preserve the nine-agent roles and legacy command names.
- Keep provider calls behind server-side adapters; never expose provider keys or a shared gateway token to mobile.
- Keep the agent registry canonical and shared by mobile and backend.
- Keep UI state distinct from real task execution state.
- Add a regression test for each parser, permission or orchestration change.
- Never commit secrets, personal profile files, uploads or generated signing material.

## Before enabling a feature
- [ ] Signed per-user gateway sessions and workspace authorization implemented; private development token removed.
- [ ] Owner-only actions require explicit, scoped, expiring approval.
- [ ] Inputs validated; paths canonicalized; rate limits and timeouts configured.
- [ ] Failure, cancellation, retry and audit behavior tested.
- [ ] No provider key, shared gateway token or privileged credential shipped to the client.
- [ ] All provider adapters verified with real test keys in a private deployment; never infer readiness from environment-variable presence alone.
- [ ] UI clearly distinguishes queued, running, waiting, completed and failed.

## Before Android release
- [ ] Install dependencies from a lockfile.
- [ ] Run typecheck and all unit tests.
- [ ] Run Expo/React Native diagnostics.
- [ ] Build a signed APK/AAB in a controlled environment.
- [ ] Install on a real device; test offline, slow network, rotation and Android Back.
- [ ] Review permissions, privacy disclosures, crash handling and data deletion.
