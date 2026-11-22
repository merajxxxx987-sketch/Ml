# Internal tool worker (foundation)

This is an internal, typed worker service—not a public API and not a production sandbox by itself.

## Included in this image
- Python 3.12 runtime and FastAPI worker API
- Git, Node.js/npm, JDK 17, ADB, ZIP utilities
- Authenticated tool probe endpoint
- APK operations: `apk.inspect` (ZIP structure, manifest presence, SHA-256), `apk.decompile` (JADX), and `apk.decode_resources` (APKTool)
- Source security scans: `source.semgrep`, `secrets.gitleaks`, and `filesystem.trivy`

Specialist images are now provided separately:
- `AndroidBuild.Dockerfile`: Android command-line tools, API 35 platform/build-tools, platform-tools/ADB, explicit Java 17 runtime and Gradle 9.9.2. It validates the SDK manager archive layout and installed ADB binary, and verifies Google's command-line-tools archive and Gradle distribution SHA-256 values.
- `ReverseEngineering.Dockerfile`: JADX 1.5.2 and APKTool 2.11.1; both archives are SHA-256 verified before installation.
- `SecurityScan.Dockerfile`: Semgrep 1.186.0, Gitleaks 8.30.0 and Trivy 0.76.2 with pinned versions/checksums.
- `compose.mobsf.yml`: optional internal-only MobSF service template. It requires an operator-supplied immutable image digest and is not yet connected to the worker API.

These are separate images to keep the attack surface smaller. The specialist images are source definitions only until a real Docker build and smoke test succeeds.

## Local build (operator-controlled environment)
```sh
docker build -t uaa-tool-worker:dev .
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=128 --memory=1g --cpus=1 \
  -e WORKER_TOKEN='replace-with-a-long-random-secret' \
  -v /absolute/path/to/job-workspaces:/workspaces:rw \
  -p 127.0.0.1:8080:8080 uaa-tool-worker:dev
```

Do not expose port 8080 publicly. The sample run command is for a local operator smoke test only; production must put an authenticated API gateway and broker in front of the worker and launch a disposable isolated worker per job. Production additionally requires network egress denial, disk quotas, per-job CPU/RAM/time limits, upload malware scanning, artifact retention controls and audit logging.

## Build specialist images (operator-controlled)
Run these commands from this directory. They download large upstream packages; do not run them in a public build host without reviewing the image and network policy first.

```sh
docker build --progress=plain -f AndroidBuild.Dockerfile -t uaa-android-build:dev .
docker build -f ReverseEngineering.Dockerfile -t uaa-reverse:dev .
docker build -f SecurityScan.Dockerfile -t uaa-security-scan:dev .
```

The Android image sets `JAVA_HOME` explicitly and runs SDK manager with an explicit SDK root. The CI smoke test also supplies that SDK root. The images use pinned versions and verify downloaded release files. The APKTool/JADX and scanner versions should be upgraded only with independently verified upstream checksums. MobSF is a separate service; set `MOBSF_IMAGE` to an immutable `image@sha256:...` reference before starting its compose profile. Never expose the MobSF UI or worker API directly to the public internet.

## API
- `GET /health`: liveness only.
- `GET /v1/tools/probe`: requires `Authorization: Bearer <WORKER_TOKEN>`.
- `POST /v1/jobs`: requires the same token. APK operations accept a workspace-relative APK file. Security scan operations accept a workspace-relative source directory and are limited to 5,000 files / 1 GiB per scan. `source.semgrep` returns rule/path/line/severity metadata; `secrets.gitleaks` runs with full redaction and never returns secret values; `filesystem.trivy` returns vulnerability/misconfiguration/secret/license counts and bounded finding metadata. All scans have a 300-second timeout and a 32 MiB report cap.

The trusted gateway must create `/workspaces/<job UUID>/` and place the uploaded file there before submitting the typed request. The worker rejects path traversal and symlink escapes. No shell string or arbitrary command is accepted.

## Current limitations
- No upload, account authentication, job broker, cancellation, event streaming, artifact store or mobile app connection yet.
- The worker process is not itself a complete per-job isolation boundary. Never run untrusted APKs or source trees through a publicly reachable persistent worker. The gateway must launch disposable, resource-limited workers with network egress restrictions.
- APK inspection reads archive metadata only; it does not decompile, execute or install an APK.
