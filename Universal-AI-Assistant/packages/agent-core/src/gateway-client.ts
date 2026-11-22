import type { AgentId } from "./team.ts";
import type { ProviderId } from "./provider-contract.ts";

export interface AgentGatewaySession {
  /** Private HTTPS gateway URL supplied by trusted app configuration. */
  baseUrl: string;
  /** Short-lived signed user access token. Never use a shared server API key here. */
  accessToken: string;
}

export interface AgentGatewayMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AgentGatewayRunRequest {
  taskId: string;
  messages: readonly AgentGatewayMessage[];
  maxOutputTokens?: number;
  temperature?: number;
}

export interface AgentGatewayAgent {
  id: AgentId;
  name: string;
  objective: string;
  responsibilities: string[];
  recommendedTools: string[];
  allowedOperations: string[];
  providerPreference: ProviderId[];
  providerConfigured: boolean;
}

export interface AgentGatewayDirectory {
  agents: AgentGatewayAgent[];
  providers: Record<ProviderId, { configured: boolean }>;
  execution: "server-side-only";
}

export interface AgentGatewayResult {
  taskId: string;
  agentId: AgentId;
  provider: ProviderId;
  model: string;
  text: string;
  finishReason: string;
  usage?: { inputTokens?: number; outputTokens?: number };
}

function endpoint(session: AgentGatewaySession, path: string): string {
  if (!session || typeof session.baseUrl !== "string" || session.baseUrl.length > 500 ||
      typeof session.accessToken !== "string" || session.accessToken.length < 16) {
    throw new Error("A valid authenticated gateway session is required.");
  }
  let parsed: URL;
  try { parsed = new URL(session.baseUrl); }
  catch { throw new Error("The agent gateway URL is invalid."); }
  const local = parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1";
  if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) {
    throw new Error("The agent gateway must use HTTPS outside local development.");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("The agent gateway URL contains unsupported components.");
  }
  return session.baseUrl.replace(/\/+$/, "") + path;
}

async function requestJson<T>(session: AgentGatewaySession, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(endpoint(session, path), {
    ...init,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: "Bearer " + session.accessToken,
      ...init?.headers
    }
  });
  const raw = await response.text();
  let payload: unknown = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { /* sanitized below */ }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" &&
      "detail" in payload && typeof (payload as {detail?:unknown}).detail === "string"
      ? (payload as {detail:string}).detail : "Agent gateway request failed.";
    throw new Error(detail);
  }
  return payload as T;
}

export function fetchAgentDirectory(
  session: AgentGatewaySession,
  signal?: AbortSignal
): Promise<AgentGatewayDirectory> {
  return requestJson<AgentGatewayDirectory>(session, "/v1/agents", { method: "GET", signal });
}

export function runRemoteAgent(
  session: AgentGatewaySession,
  agentId: AgentId,
  request: AgentGatewayRunRequest,
  signal?: AbortSignal
): Promise<AgentGatewayResult> {
  if (!request || !Array.isArray(request.messages) || request.messages.length < 1 ||
      request.messages.length > 40 || request.messages.some(message =>
        !message || !["user", "assistant"].includes(message.role) ||
        typeof message.content !== "string" || !message.content.trim() || message.content.length > 12000)) {
    throw new Error("Agent messages are invalid or outside the allowed limits.");
  }
  if (request.messages.reduce((sum, message) => sum + message.content.length, 0) > 60000) {
    throw new Error("Agent conversation exceeds the allowed input size.");
  }
  return requestJson<AgentGatewayResult>(
    session,
    "/v1/agents/" + encodeURIComponent(agentId) + "/run",
    {
      method: "POST",
      signal,
      body: JSON.stringify({
        taskId: request.taskId,
        messages: request.messages,
        maxOutputTokens: request.maxOutputTokens ?? 1024,
        temperature: request.temperature ?? 0.4
      })
    }
  );
}
