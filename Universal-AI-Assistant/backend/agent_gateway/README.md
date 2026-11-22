# Agent Gateway

This is the server-side provider adapter for all nine agents. It reads the same canonical `packages/agent-core/agent-playbooks.json` file as the mobile app, injects the trusted system prompt on the server, and calls configured provider APIs.

## Supported provider adapters

- Gemini REST Interactions API (`/v1beta/interactions`, stateless with `store: false`) with `GEMINI_API_KEY` and `GEMINI_MODEL`.
- Qwen OpenAI-compatible Chat Completions with `QWEN_API_KEY`, `QWEN_MODEL` and a workspace-specific `QWEN_BASE_URL`. The API key must belong to the same region/workspace as the endpoint.
- Groq OpenAI-compatible Chat Completions with `GROQ_API_KEY` and `GROQ_MODEL`.
- OpenRouter Chat Completions with `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`.

Cost protection: `UAA_FREE_ONLY` defaults to `true`. In this mode the gateway only permits `gemini-3.8-flash`, which is listed on Google's current free tier; Qwen, Groq, OpenRouter and other Gemini models are refused even if keys are configured. If the free quota is exhausted, the gateway returns an error instead of silently switching to a potentially billable provider. Keep Google Cloud billing disabled for a strict zero-spend setup. This policy is based on provider-published free-tier terms, which can change. Do not set `UAA_FREE_ONLY=false` unless the owner explicitly accepts possible charges.\n\nProvider/model identifiers and endpoints are server-controlled. The mobile request cannot submit an API key, arbitrary URL, custom system prompt, provider model, tool command or system message. Only temporary capacity failures (429, 5xx, network timeout) advance to the next configured provider; authentication and invalid-request failures do not.

## Required server environment

Copy `.env.example` into the hosting provider's secret/environment settings. Configure `UAA_SESSION_SIGNING_SECRET` with at least 32 random characters, plus the exact issuer and audience shared with the trusted identity service. The issuer must create short-lived HS256 JWTs containing `sub`, `workspace_id`, `jti`, `iat`, and `exp`; maximum lifetime is one hour. The gateway validates signature, issuer, audience, time claims, subject, workspace and role before accepting requests. Keep `UAA_ALLOW_LEGACY_GATEWAY_TOKEN=false`; the old shared token is supported only when explicitly enabled for isolated local development. Add one or more provider keys and matching model names. For Qwen, use a workspace-specific HTTPS endpoint and an API key from the same region.

Never commit actual keys, place them in `app.json`, Expo public variables, Android resources, or send them through chat.

## API

- `GET /health`: liveness only; reveals no provider configuration.
- `GET /v1/agents`: authenticated agent directory and boolean provider-configuration status.
- `POST /v1/agents/{agent_id}/run`: authenticated provider execution.

All `/v1/*` endpoints require `Authorization: Bearer <signed-session-JWT>`. Production defaults to short-lived signed user sessions; no login/issuer is included yet, so an external trusted identity issuer must mint these tokens. The verified principal contains a user subject, workspace ID, role and session ID. This validates identity claims but does not yet implement workspace data ACLs, owner-only administration, rate limits, usage budgets or request audit middleware. Do not embed signing secrets or shared gateway tokens in the APK.

## Local run

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export UAA_GATEWAY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn app:app --host 127.0.0.1 --port 8080
```

The service is not deployed or exposed publicly by this repository change. Live calls require real server-side keys and a private host.


## Single-owner private unlock (no user accounts)
This app is a private, single-owner tool. It does not provide public registration or multi-user login. The mobile app must never contain the unlock phrase or its hash. The owner types the command in the Admin screen; the client sends it once over HTTPS to `POST /v1/admin/unlock`. The gateway verifies it against `UAA_ADMIN_UNLOCK_HASH`, an Argon2id hash held only in the private deployment secret store, and returns a short-lived (maximum one hour) owner session token. The phrase is not written to app storage, chat history, logs or the repository. The app should keep the session token in memory only and require a fresh unlock after app restart. Protected routes accept only the fixed owner identity (`sub=owner`, `workspace_id=personal`, `role=owner`); no account creation, user directory or workspace switching exists.

Set `UAA_ADMIN_UNLOCK_HASH` out of band using an Argon2id hash generated on a trusted operator machine. Never commit the plaintext phrase or the generated hash. Configure `UAA_SESSION_SIGNING_SECRET` independently with at least 32 random bytes. The endpoint has a per-process five-attempt/15-minute throttle; a hosted deployment must additionally enforce rate limiting at its trusted edge because multiple app processes do not share the in-memory counter. Only deploy behind HTTPS. The literal owner phrase is intentionally not documented here.
