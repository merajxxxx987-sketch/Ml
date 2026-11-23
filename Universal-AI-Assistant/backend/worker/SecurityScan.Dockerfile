# Security scanner image. Versions and upstream checksums are pinned; change them only with verified release metadata.
FROM python:3.12-slim-bookworm

ARG SEMGREP_VERSION=1.186.0
ARG GITLEAKS_VERSION=8.30.0
ARG GITLEAKS_SHA256=79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e
ARG TRIVY_VERSION=0.76.2
ARG TRIVY_CHECKSUMS_SHA256=802e4ac1418ed967cd3c4b901f4f71ca00b7363ede67778665a22d9f13f58c83

ENV WORKSPACE_ROOT=/workspaces \
    TRIVY_CACHE_DIR=/opt/trivy-cache \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl tar gzip git passwd \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    pip install --no-cache-dir "semgrep==${SEMGREP_VERSION}"; \
    mkdir -p /opt/uaa-rules; \
    curl --fail --location --retry 3 "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" -o /tmp/gitleaks.tar.gz; \
    echo "${GITLEAKS_SHA256}  /tmp/gitleaks.tar.gz" | sha256sum --check --strict; \
    tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks; \
    rm /tmp/gitleaks.tar.gz; \
    curl --fail --location --retry 3 "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_checksums.txt" -o /tmp/trivy_checksums.txt; \
    echo "${TRIVY_CHECKSUMS_SHA256}  /tmp/trivy_checksums.txt" | sha256sum --check --strict; \
    curl --fail --location --retry 3 "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" -o "/tmp/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz"; \
    cd /tmp; grep "  trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz$" trivy_checksums.txt | sha256sum --check --strict; \
    tar -xzf "/tmp/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" -C /usr/local/bin trivy; \
    rm "/tmp/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" /tmp/trivy_checksums.txt

COPY semgrep-rules.yml /opt/uaa-rules/semgrep.yml
RUN semgrep --validate --config /opt/uaa-rules/semgrep.yml

WORKDIR /opt/worker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN useradd --create-home --uid 10001 worker \
    && mkdir -p /workspaces /opt/trivy-cache \
    && chmod 0555 /opt/trivy-cache \
    && chown -R worker:worker /workspaces /opt/worker \
    && chmod 2770 /workspaces
USER 10001:10001

EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
