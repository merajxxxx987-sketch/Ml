# Local-first execution and optional cloud upgrade

## Default operating model

UAA should remain useful without a paid server, paid API key, account subscription, or cloud database. The Android app is the primary runtime. Local model inference, local task history, local notes and device-lock protection should work on the device when their dependencies and device resources are available.

The current Local AI screen downloads and verifies pinned GGUF models before loading them with the on-device llama runtime. This is a user-selected capability, not a guarantee that every model will fit in memory or run quickly on every phone. The smaller model is the sensible default on constrained devices; users should be able to unload it to return RAM to other apps.

## Explicit cloud opt-in

Cloud providers are optional upgrades, not prerequisites. The owner must explicitly enable cloud use. A provider key being present, or a server being reachable, is not by itself permission to send a prompt or private project data off-device.

The shared execution policy in `packages/agent-core/src/execution-mode.ts` is intentionally pure and deterministic:

- `local_only`: use the on-device runtime or report that it is unavailable; never fall back to cloud.
- `local_first`: use local inference whenever it is available; use cloud only when the owner opted in, a provider is configured, and the endpoint is reachable.
- `cloud_first`: prefer an explicitly enabled and configured cloud provider; otherwise use local inference when available.

No mode may silently transmit data to a cloud provider. Provider authentication failures and policy denials must not trigger provider fallback.

## Keep the future upgrade path

- Keep provider IDs, model IDs, endpoint configuration and credential storage behind adapters. Do not place API keys in the APK, AsyncStorage, source control, crash reports or task logs.
- When cloud mode is enabled later, keep provider secrets on a private gateway and use short-lived owner-scoped sessions from the phone.
- Keep SQLite/local task history as the offline source of truth. A future sync layer should be additive and conflict-aware, not a mandatory replacement.
- Keep agent playbooks and typed tool contracts independent of a specific model vendor. Cloud models should not gain additional tool permissions just because they are more capable.
- Preserve owner approval for project changes, device actions, external writes and other consequential operations regardless of execution mode.
- Make data-sharing consent, provider status, quota/reset metadata and cloud connection state visible and revocable in settings.

## Current limitations

The Android app has an on-device inference screen and the backend has provider adapter contracts, but this does not mean the full nine-agent team already runs locally as nine independent LLM processes. On a low-memory phone, the coordinator should schedule specialists sequentially or use bounded lightweight local routines. Cloud team execution remains unavailable until the owner deliberately configures and deploys a private gateway and provider credentials.

No paid hosting or API is required for the current local-first development path. Later cloud deployment may introduce provider limits, hosting limits, data-sharing terms and operational costs; check those before enabling it.
