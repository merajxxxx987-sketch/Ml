# Agent Gateway

This is the server-side provider adapter for all nine agents. It reads the same canonical `packages/agent-core/agent-playbooks.json` file as the mobile app, injects the trusted system prompt on the server, and calls configured provider APIs.

## Supported provider adapters

- Gemini REST Interactions API (`/v1beta/interactions`, stateless with `store: false`) with `GEMINI_API_KEY` and `GEMINI_MODEL`.
- Qwen OpenAI-compatible Chat Completions with `QWEN_API_KEY`, `QWEN_MODEL` and a workspace-specific `QWEN_BASE_URL`. The API key must belong to the same region/workspace as the endpoint.
- Groq OpenAI-compatible Chat Completions with `GROQ_API_KEY` and `GROQ_MODEL`.
- OpenRouter Chat Completions with `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`.

Cost protection: `UAA_FREE_ONLY` defaults to `true`. In this mode the gateway only permits `gemini-3.8-flash`, which is listed on Google's current free tier; Qwen, Groq, OpenRouter and other Gemini models are refused even if keys are configured. If the free quota is exhausted, the gateway returns an error instead of silently switching to a potentially billable provider. Keep Google Cloud billing disabled for a strict zero-spend setup. This policy is based on provider-published free-tier terms, which can change. Do not set `UAA_FREE_ONLY=false` unless the owner explicitly accepts possible charges.\n\nProvider/model identifiers and endpoints are server-controlled. The mobile request cannot submit an API key, arbitrary URL, custom system prompt, provider model, tool command or system message. Only temporary capacity failures (429, 5xx, network timeout) advance to the next configured provider; authentication and invalid-request failures do not.

## Required server environment

Copy `.env.example` into the hosting provider's secret/environment settings. Generate `UAA_GATEWAY_TOKEN` with at least 32 random characters. Add one or more provider keys and matching model names. For Qwen, use a workspace-specific HTTPS endpoint and an API key from the same region.

Never commit actual keys, place them in `app.json`, Expo public variables, Android resources, or send them through chat.

## API

- `GET /health`: liveness only; reveals no provider configuration.
- `GET /v1/agents`: authenticated agent directory and boolean provider-configuration status.
- `POST /v1/agents/{agent_id}/run`: authenticated provider execution.

All `/v1/*` endpoints require `Authorization: Bearer <UAA_GATEWAY_TOKEN>`. This shared-token mode is for a private development gateway only. Before connecting the public mobile app, replace it with signed per-user sessions, owner identity, workspace ACLs, rate limits, usage budgets and audit records. Do not embed this shared token in the APK.

## Local run

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export UAA_GATEWAY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn app:app --host 127.0.0.1 --port 8080
```

The service is not deployed or exposed publicly by this repository change. Live calls require real server-side keys and a private host.
