FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY backend/agent_gateway/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 --create-home gateway
COPY backend/agent_gateway/app.py ./app.py
COPY backend/agent_gateway/session_auth.py ./session_auth.py
COPY backend/agent_gateway/session_store.py ./session_store.py
COPY backend/agent_gateway/passkey_auth.py ./passkey_auth.py
COPY backend/agent_gateway/device_lock_auth.py ./device_lock_auth.py
COPY backend/agent_gateway/github_bridge.py ./github_bridge.py
COPY backend/agent_gateway/github_proposals.py ./github_proposals.py
COPY backend/agent_gateway/worker_bridge.py ./worker_bridge.py
COPY backend/agent_gateway/tool_dispatcher.py ./tool_dispatcher.py
COPY backend/agent_gateway/agent_tool_loop.py ./agent_tool_loop.py
COPY backend/agent_gateway/agent_team.py ./agent_team.py
COPY backend/agent_gateway/chat_store.py ./chat_store.py
COPY backend/agent_gateway/agent_config_store.py ./agent_config_store.py
COPY backend/agent_gateway/project_store.py ./project_store.py
COPY backend/agent_gateway/project_proposals.py ./project_proposals.py
COPY backend/agent_gateway/team_run_store.py ./team_run_store.py
COPY backend/agent_gateway/tool_audit.py ./tool_audit.py
COPY backend/broker/audit_log.py ./audit_log.py
COPY backend/broker/artifact_store.py ./artifact_store.py
COPY backend/broker/job_store.py ./job_store.py
COPY backend/broker/mobsf_config.py ./mobsf_config.py
COPY backend/broker/mobsf_backend.py ./mobsf_backend.py
COPY backend/broker/mobsf_client.py ./mobsf_client.py
COPY backend/broker/scanner_adapter.py ./scanner_adapter.py
COPY backend/broker/source_archive_scanner.py ./source_archive_scanner.py
COPY packages/agent-core/agent-playbooks.json ./agent-playbooks.json
RUN sed -i 's|Path(__file__).resolve().parents\[2\] / "packages" / "agent-core" / "agent-playbooks.json"|Path(__file__).resolve().parent / "agent-playbooks.json"|' app.py \
    && mkdir -p /data \
    && chown -R gateway:gateway /app /data

USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
