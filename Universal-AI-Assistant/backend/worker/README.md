# Internal tool worker (foundation)

This is an internal, typed worker service—not a public API and not a production sandbox by itself.

## Included in this image
- Python 3.12 runtime and FastAPI worker API
- Git, Node.js/npm, JDK 17, ADB, ZIP utilities
- Authenticated tool probe endpoint
- First read-only operation: `apk.inspect` (ZIP structure, manifest presence, SHA-256)

JADX, APKTool, Android SDK command-line tools/Gradle, MobSF, Semgrep, Gitleaks, Trivy and Maestro are **not installed by this first image**. A probe reports the actual executable presence; it never fabricates availability.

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

## API
- `GET /health`: liveness only.
- `GET /v1/tools/probe`: requires `Authorization: Bearer <WORKER_TOKEN>`.
- `POST /v1/jobs`: requires the same token and currently accepts only `{"job_id":"UUID","operation":"apk.inspect","input_path":"input.apk"}`.

The trusted gateway must create `/workspaces/<job UUID>/` and place the uploaded file there before submitting the typed request. The worker rejects path traversal and symlink escapes. No shell string or arbitrary command is accepted.

## Current limitations
- No upload, account authentication, job broker, cancellation, event streaming, artifact store or mobile app connection yet.
- The worker process is not itself a complete per-job isolation boundary. Never run untrusted APKs through a publicly reachable persistent worker.
- APK inspection reads archive metadata only; it does not decompile, execute or install an APK.
