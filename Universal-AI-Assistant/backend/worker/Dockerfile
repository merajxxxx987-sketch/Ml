# Internal worker image. Build and run as an unprivileged user.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WORKSPACE_ROOT=/workspaces

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git openjdk-17-jdk-headless nodejs npm adb zip unzip passwd \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/worker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
RUN useradd --create-home --uid 10001 worker \
    && mkdir -p /workspaces \
    && chown -R worker:worker /workspaces /opt/worker \
    && chmod 2770 /workspaces
USER 10001:10001

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
