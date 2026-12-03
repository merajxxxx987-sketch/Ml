# Security model (foundation)

## Non-negotiable boundaries
- `Admin/` means urgent priority and Atlas-first routing only. It is not identity, authentication, authorization, or an approval.
- The mobile app is an untrusted client. All owner checks, approval checks, rate limits, provider credentials and file access must be enforced by a trusted backend.
- Never ship provider API keys in the app. Never commit `.env`, credentials, private profile data, signing keys or user uploads.
- File tools must be restricted to an explicitly selected workspace root. Reject traversal, absolute paths, credential files and private profile files. Resolve symlinks on the server before access.
- Destructive actions, deployment, agent administration and secret management require an authenticated owner plus a separately recorded explicit approval.
- Log actor, action, target, decision, timestamp and approval reference. Do not log secrets or message contents unnecessarily.

## Current code boundary
The `security.ts` helpers are deterministic policy utilities for shared tests and UI feedback. They are not a complete authentication system and cannot secure a remote service by themselves. Backend routes must independently verify the session, owner identity, approval record, workspace permissions and path after canonicalization.

## Approval lifecycle to implement server-side
1. Create a pending approval containing a scoped action, target, requester and expiry.
2. Show the exact change/impact to the owner.
3. Require a separate authenticated owner confirmation.
4. Execute once using an idempotency key; reject expired, reused or modified approvals.
5. Record result and audit event. Allow cancellation before execution.

## Privacy
Do not import the legacy `USER_PROFILE.md`. Keep private user context outside source control and outside logs. Uploaded files need per-user access control, size/type limits, malware scanning and expiry policy.

## Existing root archive warning
The original `SPIDER-Android-main.zip` remains in the repository root and contains a `UNIVERSAL_AGENT/USER_PROFILE.md` file. The new project does not copy that profile, but the existing archive is still part of this public repository and can be downloaded. Before sharing the repository publicly, either make the repository private or remove/replace the archive with a sanitized copy that excludes personal profile data. `.gitignore` does not protect files that are already committed.
