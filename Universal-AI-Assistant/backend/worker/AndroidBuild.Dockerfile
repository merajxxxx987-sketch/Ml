# Android SDK worker image. The upstream command-line-tools archive hash is mandatory.
FROM python:3.12-slim-bookworm

ARG ANDROID_CMDLINE_TOOLS_SHA256=2d2d50857e4eb553af5a6dc3ad507a17adf43d115264b1afc116f95c92e5e258
ARG ANDROID_API_LEVEL=35
ARG ANDROID_BUILD_TOOLS=35.0.0
ARG GRADLE_VERSION=9.9.2
ARG GRADLE_SHA256=971fcd7150ca4ba04852c0b2ca0d2d0ab9468e14b03473eab19528809914c76b

ENV ANDROID_SDK_ROOT=/opt/android-sdk \
    ANDROID_HOME=/opt/android-sdk \
    JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 \
    PATH=/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/platform-tools:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    WORKSPACE_ROOT=/workspaces \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl unzip openjdk-17-jdk-headless git passwd \
    && test -x "$JAVA_HOME/bin/java" \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test -n "$ANDROID_CMDLINE_TOOLS_SHA256"; \
    mkdir -p "$ANDROID_SDK_ROOT/cmdline-tools"; \
    curl --fail --show-error --location --retry 3 --retry-all-errors "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip" -o /tmp/android-tools.zip; \
    echo "${ANDROID_CMDLINE_TOOLS_SHA256}  /tmp/android-tools.zip" | sha256sum --check --strict; \
    mkdir -p /tmp/android-tools-unpack; \
    unzip -q /tmp/android-tools.zip -d /tmp/android-tools-unpack; \
    test -x /tmp/android-tools-unpack/cmdline-tools/bin/sdkmanager; \
    mv /tmp/android-tools-unpack/cmdline-tools "$ANDROID_SDK_ROOT/cmdline-tools/latest"; \
    rm -rf /tmp/android-tools.zip /tmp/android-tools-unpack; \
    yes | "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_SDK_ROOT" --licenses >/dev/null; \
    "$ANDROID_SDK_ROOT/cmdline-tools/latest/bin/sdkmanager" --sdk_root="$ANDROID_SDK_ROOT" "platform-tools" "platforms;android-${ANDROID_API_LEVEL}" "build-tools;${ANDROID_BUILD_TOOLS}"; \
    test -x "$ANDROID_SDK_ROOT/platform-tools/adb"; \
    chmod -R a+rX "$ANDROID_SDK_ROOT"

RUN set -eux; \
    curl --fail --show-error --location --retry 3 --retry-all-errors "https://services.gradle.org/distributions/gradle-${GRADLE_VERSION}-bin.zip" -o /tmp/gradle.zip; \
    echo "${GRADLE_SHA256}  /tmp/gradle.zip" | sha256sum --check --strict; \
    unzip -q /tmp/gradle.zip -d /opt; \
    rm /tmp/gradle.zip; \
    test -x "/opt/gradle-${GRADLE_VERSION}/bin/gradle"; \
    ln -s "/opt/gradle-${GRADLE_VERSION}/bin/gradle" /usr/local/bin/gradle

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
