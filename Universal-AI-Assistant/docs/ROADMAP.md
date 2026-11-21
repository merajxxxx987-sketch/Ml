# Roadmap

## Phase 0 — foundation
- [x] Confirm separate repository and product rules.
- [x] Define nine-agent registry and responsibilities.
- [x] Add provider-neutral task/orchestration contracts.
- [x] Add mobile starter source.
- [x] Add Admin/ urgent routing to Atlas; it is not authentication (parser tests passed).
- [ ] Run dependency install, typecheck and Android build in a real environment.

## Phase 1 — mobile MVP
- [ ] Home, Team Directory, task queue and Admin read-only preview (UI code committed; runtime verification pending).
- [ ] Local task persistence (AsyncStorage code committed; device verification pending).
- [ ] Main conversational chat and per-agent chat.
- [ ] Bangla/English switch and offline/error states.
- [ ] Live task activity after a real backend runner exists.

## Phase 2 — real AI and research
- [ ] Secure backend API and secret management.
- [ ] Integrate Gemini, Qwen, Groq and OpenRouter one at a time, free-first.
- [ ] Web search with citations and YouTube search.
- [ ] Delegation, handoffs, cross-review, usage limits and fallback.
- [ ] Remote Agent create/update/delete/invite/pairing with authorization.
- [ ] Persistent conversations, agent memory and standing instructions.
- [ ] Widget chat/session and file upload with scoped access controls.
- [ ] Pending approval and draft system; realtime updates.

## Phase 3 — coding workspace
- [ ] Project templates and file workspace.
- [ ] Authorized GitHub integration.
- [ ] Isolated build/test jobs for supported project types.
- [ ] Logs, artifacts and review reports.

## Phase 4 — Android release
- [ ] Owner verification and privileged-action approval.
- [ ] App identity, icon, permissions and signing.
- [ ] Build APK/AAB.
- [ ] Install and test on a real Android device.
- [ ] Versioned release with known limitations.

Only mark an item complete after implementation and verification. Mocks and placeholders must be labeled.
