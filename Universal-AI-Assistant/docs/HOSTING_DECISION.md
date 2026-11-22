# Free-first hosting decision record

Updated: 2026-11-22

## Requirements
- $0 monthly spend and no paid fallback by default.
- HTTPS endpoint for the Android app.
- Durable private storage for owner sessions, device registrations, proposals, job metadata and audit records.
- Private object storage for quarantined APK/source uploads.
- No public worker endpoint and no deployment of untrusted APK tools in the public gateway process.
- Never expose API keys, GitHub tokens, unlock hashes or worker tokens in the APK.

## Candidate: Render Free web service + Neon Free Postgres/Object Storage

### Render Free web service
Official documentation currently states:
- Free web services and Docker-based web services are available at $0; Render advertises no credit card required for free Docker hosting.
- 750 free instance hours per workspace per month.
- Free web services sleep after 15 minutes without inbound traffic and may take about one minute to wake.
- The local filesystem is ephemeral; local SQLite files and uploads are lost on restarts, redeploys or spin-down.
- Free web services cannot attach persistent disks or run background workers/cron jobs.
- Free Render Postgres expires after 30 days.
- Free web services support custom domains and managed TLS.
Sources: https://render.com/docs/free and https://render.com/hosting/docker

### Neon Free Postgres and Object Storage
Official Neon plan documentation currently states:
- Free Postgres: 1 GB storage per project, 100 compute-hours per project per month, 5 GB public network transfer.
- Free compute automatically scales to zero after five minutes of inactivity and resumes on next query.
- Free Neon Object Storage: 5 GB per project; S3-compatible.
Sources: https://neon.com/docs/introduction/plans and https://neon.com/blog/neon-backend-is-ga

## Architecture implications
- Render can host only the stateless HTTPS gateway on the free tier. Cold starts and restarts are expected.
- Do NOT deploy the current SQLite-backed gateway unchanged on Render Free. The session registry, device registry, GitHub proposal queue, broker queue, audit data and artifact metadata currently expect persistent SQLite files.
- Before deployment, migrate durable metadata stores to a tested Postgres adapter (or another genuinely persistent managed database). Store uploaded APK/source objects in private object storage, not Render's filesystem.
- Render Free cannot host the long-running private worker service. Worker execution needs a separate isolated execution path, such as a tightly scoped ephemeral GitHub Actions workflow or another approved compute host; it must not be simulated inside the API process.
- The current broker and artifact primitives are not yet wired to this external storage/worker architecture.
- A Render-generated `onrender.com` URL already provides HTTPS. A custom DuckDNS hostname is optional. If using `merajuaa.duckdns.org`, verify the full DNS name and Render's custom-domain verification records first; do not assume a DuckDNS updater should continue overwriting the Render A record.
- No hosting account, database, bucket or deployment has been created. This document is an engineering candidate, not a claim of a live service.

## Decision gate
Do not deploy until:
1. Postgres schema/migrations and adapters pass the complete test suite.
2. Session/device/proposal/broker/audit persistence survives service restarts.
3. Artifact object storage is private, checksum-bound and quarantine-first.
4. Worker execution has an independent authentication boundary and resource/egress isolation.
5. Spend limits are configured and all paid-provider fallbacks remain disabled.


## Implemented in the gateway (partial migration)
- The owner session registry and owner-unlock attempt throttle now support a managed PostgreSQL database when `UAA_DATABASE_URL` is set. SQLite remains the local-development fallback.
- PostgreSQL tables are created idempotently by the session-store adapter: `uaa_owner_sessions` and `uaa_unlock_attempts`. Session IDs, issue/expiry checks, revocation and per-client throttling are preserved.
- The adapter uses parameterized SQL, a short connection timeout and PostgreSQL transaction-scoped advisory locking for atomic per-client unlock throttling.
- The gateway image now installs the pinned psycopg 3 binary driver through requirements.
- IMPORTANT: this is only the first persistence slice. Device-lock keys/challenges, GitHub proposals, worker broker metadata, audit records and artifact metadata still use their own SQLite stores. Do NOT deploy on ephemeral storage until each is migrated and restart-tested. No live database is provisioned or connected by this code change.

- Follow-up implementation: the shared `UAA_DATABASE_URL` PostgreSQL backend now also covers the owner device-lock registry/challenges and the GitHub approval proposal queue. The device-lock adapter uses BYTEA for key/challenge material and a transaction-scoped advisory lock around one-time challenge verification/enrollment. The proposal adapter preserves the explicit approval transaction and stale-base checks. SQLite remains the default for local development.
- Still NOT migrated: worker broker/job records, audit records, artifact metadata and quarantine file objects. Do not consider the full durability gate passed yet; those stores and object storage still need migration, restart tests and access-control verification.
