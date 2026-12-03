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

The trusted gateway must create `/workspaces/<job UUID>/` and place the uploaded file there before submitting the typed request. The worker rejects path traversal and symlink escapes. No shell string or arbitrary command is accepted. Each scanner/decompiler child process runs in its own process group with Linux `RLIMIT_CPU`, `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NOFILE` and `RLIMIT_NPROC` limits; defaults are 300 CPU seconds, 4 GiB address space per process, 256 MiB per output file, 256 open descriptors and 64 processes per user. Operators can tune `MAX_PROCESS_MEMORY_BYTES` and `MAX_PROCESS_FILE_BYTES`. `POST /v1/jobs/<job UUID>/cancel` with the worker bearer token terminates the active process group and reports cancellation to the running request.

## Current limitations
- No upload, account authentication, broker-to-worker cancellation relay, event streaming, artifact store or mobile app connection yet.
- These RLIMITs are per-process guardrails, not aggregate per-job cgroup quotas. They do not provide a total workspace disk quota or block network egress. The worker process is not itself a complete per-job isolation boundary. Never run untrusted APKs or source trees through a publicly reachable persistent worker. The gateway must launch disposable per-job containers/VMs with aggregate CPU/RAM/PID/disk quotas, read-only base filesystems, restricted mounts and network egress disabled.
- APK inspection reads archive metadata only; it does not decompile, execute or install an APK.


## Internal MobSF TLS edge
- `compose.mobsf.yml` now defines an optional `mobsf_tls` Nginx edge beside MobSF. Both services are on the explicitly named Docker network `uaa_mobsf_scanner_internal` with `internal: true`; neither publishes a host port. The broker's deployment must attach to this exact network as an external network to reach the TLS edge.
- Nginx accepts TLS 1.2/1.3 on container port 8443 and proxies only to the MobSF service on the private network. The broker must connect to the TLS edge using a DNS name covered by the certificate SAN and trust the issuing CA; keep normal hostname/certificate verification enabled.
- Supply `MOBSF_IMAGE` and `MOBSF_TLS_PROXY_IMAGE` as independently verified immutable `image@sha256:<64-hex>` references. Also supply `MOBSF_TLS_CONFIG_FILE`, `MOBSF_TLS_CERT_FILE`, and `MOBSF_TLS_KEY_FILE` as operator-managed host paths. The private key must be readable by the proxy but not exposed to the app or committed to Git.
- The proxy drops all Linux capabilities except SETUID/SETGID needed by the Nginx master to start workers under its unprivileged account. Its cache and runtime paths use tmpfs; the cache tmpfs is owned by Nginx UID/GID 101.
- The checked-in Nginx config uses `mobsf.internal` as its example server name; replace it and the certificate SAN together if another internal DNS name is used. Configure `MOBSF_BASE_URL=https://mobsf.internal:8443` and the exact matching host allowlist in the broker.
- This is a hardened deployment template, not a deployed endpoint. The Docker network remains isolated; an operator must attach the broker to the same private network and provision certificates/secrets. Do not publish 8443 or the MobSF UI to the internet.


## Source scan offline database requirement
The worker invokes Trivy with `--offline-scan`; no vulnerability database update is attempted from a job. Before enabling source archive scans, an operator must mount a verified read-only Trivy cache at `TRIVY_CACHE_DIR` (default `/opt/trivy-cache`) containing the current vulnerability database and metadata. The worker passes this explicit cache path to Trivy while keeping its per-job HOME isolated. If the DB is absent or stale enough to block scanning, Trivy fails and the artifact remains quarantined / the broker job fails. Do not relax offline mode merely to make a scan pass; use a separate controlled database update process with reviewed provenance.


## Offline Semgrep rule pack
The security scanner image bundles a small reviewed Semgrep rule pack at /opt/uaa-rules/semgrep.yml and validates it during image build. Source scans use this local configuration and --no-git-ignore; they do not fetch Semgrep rules from a remote registry at job time. The included rules are baseline checks for dynamic eval/exec, shell=True, os.system, disabled TLS verification and JavaScript child_process.exec. They are not a replacement for a larger organization-specific ruleset; add reviewed rules to the image and keep CI validation enabled.
