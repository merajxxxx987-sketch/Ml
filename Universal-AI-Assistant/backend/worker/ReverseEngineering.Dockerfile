# Build only with SHA-256 values independently verified against upstream release metadata.
FROM python:3.12-slim-bookworm

ARG JADX_VERSION=1.5.2
ARG JADX_SHA256=5a8b480839c9c61527895d81d5572182279d973abe112047417f237df958a3aa
ARG APKTOOL_VERSION=2.11.1
ARG APKTOOL_SHA256=56d59c524fc764263ba8d345754d8daf55b1887818b15cd3b594f555d249e2db=56d59c524fc764263ba8d345754d8daf55b1887818b15cd3b594f555d249e2db

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORKSPACE_ROOT=/workspaces

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl unzip openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test -n "$JADX_VERSION" && test -n "$JADX_SHA256"; \
    test -n "$APKTOOL_VERSION" && test -n "$APKTOOL_SHA256"; \
    mkdir -p /opt/tools/jadx; \
    curl --fail --location --retry 3 "https://github.com/skylot/jadx/releases/download/v${JADX_VERSION}/jadx-${JADX_VERSION}.zip" -o /tmp/jadx.zip; \
    echo "${JADX_SHA256}  /tmp/jadx.zip" | sha256sum --check --strict; \
    unzip -q /tmp/jadx.zip -d /opt/tools/jadx; \
    rm /tmp/jadx.zip; \
    curl --fail --location --retry 3 "https://github.com/iBotPeaches/Apktool/releases/download/v${APKTOOL_VERSION}/apktool_${APKTOOL_VERSION}.jar" -o /opt/tools/apktool.jar; \
    echo "${APKTOOL_SHA256}  /opt/tools/apktool.jar" | sha256sum --check --strict; \
    printf '#!/bin/sh\nexec java -jar /opt/tools/apktool.jar "$@"\n' > /usr/local/bin/apktool; \
    chmod 0755 /usr/local/bin/apktool; \
    chmod 0755 /opt/tools/jadx/bin/jadx; \
    printf '#!/bin/sh\nexec /opt/tools/jadx/bin/jadx "$@"\n' > /usr/local/bin/jadx; \
    chmod 0755 /usr/local/bin/jadx

WORKDIR /opt/worker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN useradd --create-home --uid 10001 worker \
    && mkdir -p /workspaces \
    && chown -R worker:worker /workspaces /opt/worker /opt/tools
USER 10001:10001

EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
