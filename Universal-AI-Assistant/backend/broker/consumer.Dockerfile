# Private broker consumer image. Run with shared broker/artifact storage and worker workspace volumes.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UAA_WORKER_WORKSPACE_ROOT=/workspaces

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates passwd \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/uaa-broker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home --uid 10002 broker-consumer \
    && mkdir -p /data /workspaces \
    && chown -R broker-consumer:broker-consumer /opt/uaa-broker /data /workspaces
USER 10002:10002

CMD ["python", "worker_consumer.py"]
