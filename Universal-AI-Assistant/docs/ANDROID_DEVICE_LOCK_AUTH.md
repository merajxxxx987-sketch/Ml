# Android device-lock owner authentication

## Product decision

Replace the WebAuthn/passkey activation flow with Android's built-in device credential prompt. The owner can verify using an enrolled fingerprint or the phone's existing PIN, pattern, or password. The app never reads, stores, or transmits the device credential.

This removes the WebAuthn relying-party domain, Android Digital Asset Links, Credential Manager association, and APK signing-certificate fingerprint setup. A public HTTPS gateway is still required for remote owner operations.

## Security design (required before implementation is enabled)

A local prompt alone is not sufficient to authorize backend requests. Use a device-bound Android Keystore key so the server can verify that the owner approved a fresh challenge:

1. The owner completes the existing one-time owner recovery unlock over HTTPS.
2. The app asks the native Android module to create a P-256 EC signing key in Android Keystore. The private key is non-exportable and requires per-operation user authentication.
3. Configure the key with user authentication required and authenticator types `BIOMETRIC_STRONG | DEVICE_CREDENTIAL`. On supported Android versions, this allows fingerprint or the system PIN/pattern/password prompt to authorize use of the key.
4. The app sends only the public key to the gateway during an owner-authenticated enrollment ceremony. The gateway stores the public key and a revocable device record in its private database.
5. On later unlock, the gateway issues a cryptographically random, short-lived, single-use challenge. The native module displays Android's system authentication prompt and signs the challenge with the Keystore private key only after successful user verification.
6. The gateway verifies the ECDSA signature, challenge expiry, one-time use, registered device status, and rate limit before issuing the normal short-lived owner session.
7. App restart clears the in-memory bearer token. The device-lock flow obtains a new session without requiring the owner recovery command on every restart.

The device PIN/pattern/password and biometric data are handled only by Android. They are never sent to UAA.

## Android implementation notes

- Implement as a small Expo native module in Kotlin, included in the generated Android project.
- Use `BiometricPrompt` with `BIOMETRIC_STRONG | DEVICE_CREDENTIAL`; do not set a custom negative button when device credentials are enabled.
- Generate the key using `AndroidKeyStore`, EC, P-256, SHA-256, signing purpose, and per-use authentication.
- Use `setUserAuthenticationParameters(0, AUTH_BIOMETRIC_STRONG | AUTH_DEVICE_CREDENTIAL)` on supported API levels.
- The CryptoObject must wrap the signing operation so authentication authorizes that exact signature, not merely a UI state flag.
- The native module returns only the signature and public-key material needed for the protocol. It must never expose the private key.
- If the secure lock screen is removed or reset and Android invalidates the key, fail closed and use the existing owner recovery procedure to enroll a replacement device key.
- Test on the target Redmi 13C / Android 15 with fingerprint, pattern fallback, cancelled prompt, wrong pattern, lockout, process restart, app reinstall, and secure-lock reset.

## Gateway protocol

Proposed owner-authenticated enrollment routes:
- `POST /v1/admin/device-lock/registration/challenge`
- `POST /v1/admin/device-lock/registration/verify`

Proposed public unlock routes:
- `POST /v1/admin/device-lock/authentication/challenge`
- `POST /v1/admin/device-lock/authentication/verify`

Protocol requirements:
- 256-bit random challenge; maximum 2-minute lifetime; consume atomically exactly once.
- Bind each challenge to a registered device ID and ceremony type.
- Verify ECDSA P-256/SHA-256 signature against the stored public key.
- Limit registered owner devices; allow owner-authenticated revocation.
- Persist challenge, device and rate-limit state in the private database; do not rely on per-process in-memory throttles alone.
- Do not accept a client-supplied role, owner ID, expiry or workspace. The server issues the fixed owner session only after successful verification.
- Keep the existing recovery command available until device-lock enrollment and recovery have been tested end-to-end.

## Implementation status — 2026-11-22

**Source implementation is now present; runtime verification is pending.**

- Backend: persistent SQLite device registry, P-256 public-key validation, owner-only enrollment, 120-second single-use registration/authentication challenges, ECDSA/SHA-256 verification, per-client persistent attempt throttling, device listing and revocation routes.
- Native Android: local Expo module uses Android Keystore P-256 key generation and a CryptoObject-backed BiometricPrompt allowing `BIOMETRIC_STRONG | DEVICE_CREDENTIAL` (fingerprint or phone PIN/pattern/password). The private key never leaves Android.
- Mobile: typed gateway calls and Admin UI now use device-lock registration/unlock instead of the WebAuthn UI. The original owner command remains the recovery/enrollment path.
- Regression tests cover registration, invalid signatures, challenge replay, device revocation, rate limiting and typed mobile client requests.
- Dockerfile and environment example include the new device-lock module/database.

**Verification status — 2026-12-03:** Agent Core unit/gateway tests, mobile typecheck, Android JavaScript bundle export, native Expo prebuild and ARM64 debug APK assembly/output verification passed in GitHub Actions on commit `9674031aef0eded383230893b0c4cfea3a53a61f`. The APK artifact was uploaded successfully. Physical BiometricPrompt, fingerprint and device-credential fallback testing on the Redmi 13C / Android 15 is still pending. Keep the recovery command available and do not claim production-ready login until that device test passes.

Legacy WebAuthn backend source/dependency remains temporarily for rollback, but its mobile UI is removed and setup guide is deprecated. Do not configure passkey RP IDs, Asset Links or signing fingerprints. Remove the legacy implementation only after successful physical-device end-to-end verification.
