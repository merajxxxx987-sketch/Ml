# Owner passkey activation

The app stays single-owner. No public sign-up, email, SMS OTP or typed secondary password is introduced.

## Required deployment values

Set these only in the private gateway environment after a stable HTTPS domain is assigned:

- `UAA_PASSKEY_RP_ID`: the relying-party domain, such as `assistant.example.com` (hostname only, no scheme or path).
- `UAA_PASSKEY_ORIGIN`: for the Android app, `android:apk-key-hash:<BASE64URL_SHA256_SIGNING_CERTIFICATE>`.
- `UAA_AUTH_DB_PATH=/data/uaa-auth.sqlite3`: store the SQLite file on a persistent private volume mounted at `/data`.

The app server must also serve the Android Digital Asset Links document at:

`https://<UAA_PASSKEY_RP_ID>/.well-known/assetlinks.json`

Example structure (replace every placeholder with the final package name and actual signing fingerprint; do not publish a placeholder):

```json
[
  {
    "relation": [
      "delegate_permission/common.handle_all_urls",
      "delegate_permission/common.get_login_creds"
    ],
    "target": {
      "namespace": "android_app",
      "package_name": "com.rxmeraj.universalaiassistant",
      "sha256_cert_fingerprints": ["<SHA256_CERTIFICATE_FINGERPRINT>"]
    }
  }
]
```

## Signing fingerprint

Android Credential Manager identifies the app using the SHA-256 fingerprint of the certificate that signs the installed APK. The gateway's allowed origin uses the same fingerprint converted from hexadecimal bytes to unpadded Base64URL and prefixed with `android:apk-key-hash:`.

The final APK must be signed with the certificate whose fingerprint is listed in Asset Links and the gateway allowlist. Debug and release certificates are different; if both are intentionally supported, each exact fingerprint must be explicitly allowlisted. Never guess or reuse a fingerprint.

## Enrollment and recovery

1. Deploy the gateway with HTTPS, a persistent `/data` volume and the passkey configuration above.
2. Unlock once using the existing `Admin/ @unlock/chat` command.
3. In Admin, choose **Register another passkey** and complete Android Credential Manager's device verification.
4. Keep the original Admin command as the recovery route until a second trusted passkey is enrolled and tested.
5. Test passkey unlock after a full app restart and confirm a fresh short-lived owner session is issued.

The gateway stores only the passkey public key, credential ID, transport metadata and signature counter. The private key stays with the device credential provider. Enrollment requires a current signed owner session. Authentication uses a new, single-use five-minute challenge and server-side signature, RP ID, origin and user-verification checks.

Do not expose the gateway before HTTPS, edge rate limiting, private database persistence and the final app-signing identity are configured.
