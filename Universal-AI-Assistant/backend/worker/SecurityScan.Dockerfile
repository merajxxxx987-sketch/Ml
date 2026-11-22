# Security scanner image. All release versions and upstream SHA-256 values are mandatory.
FROM python:3.12-slim-bookworm

ARG SEMGREP_VERSION
ARG GITLEAKS_VERSION
ARG GITLEAKS_SHA256
ARG TRIVY_VERSION
ARG TRIVY_SHA256

ENV WORKSPACE_ROOT=/workspaces \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl tar gzip git \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test -n "$SEMGREP_VERSION"; \
    test -n "$GITLEAKS_VERSION" && test -n "$GITLEAKS_SHA256"; \
    test -n "$TRIVY_VERSION" && test -n "$TRIVY_SHA256"; \
    pip install --no-cache-dir "semgrep==${SEMGREP_VERSION}"; \
    curl --fail --location --retry 3 "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" -o /tmp/gitleaks.tar.gz; \
    echo "${GITLEAKS_SHA256}  /tmp/gitleaks.tar.gz" | sha256sum --check --strict; \
    tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks; \
    rm /tmp/gitleaks.tar.gz; \
    curl --fail --location --retry 3 "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" -o /tmp/trivy.tar.gz; \
    echo "${TRIVY_SHA256}  /tmp/trivy.tar.gz" | sha256sum --check --strict; \
    tar -xzf /tmp/trivy.tar.gz -C /usr/local/bin trivy; \
    rm /tmp/trivy.tar.gz

WORKDIR /opt/worker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN useradd --create-home --uid 10001 worker \
    && mkdir -p /workspaces \
    && chown -R worker:worker /workspaces /opt/worker
USER 10001:10001

EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
