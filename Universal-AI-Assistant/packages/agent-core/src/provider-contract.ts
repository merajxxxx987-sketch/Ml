import type { AgentId } from "./team.ts";

/** Provider identifiers are configuration keys, never credential names or API URLs. */
export type ProviderId = "gemini" | "qwen" | "groq" | "openrouter";
export type ProviderMessageRole = "system" | "user" | "assistant";
export type ProviderFailureKind =
  | "rate_limit"
  | "unavailable"
  | "timeout"
  | "authentication"
  | "invalid_request"
  | "policy"
  | "unknown";

export interface ProviderMessage {
  role: ProviderMessageRole;
  content: string;
}

/**
 * Mobile-safe task contract. It deliberately contains no API key, bearer token,
 * provider base URL, arbitrary headers, or raw tool/shell command.
 * The trusted backend derives actor/workspace identity from the signed session.
 */
export interface ProviderTaskRequest {
  taskId: string;
  agentId: AgentId;
  providerPreference: readonly ProviderId[];
  model: string;
  messages: readonly ProviderMessage[];
  maxOutputTokens: number;
  temperature?: number;
}

export interface ProviderUsage {
  inputTokens?: number;
  outputTokens?: number;
}

export interface ProviderTaskResult {
  taskId: string;
  provider: ProviderId;
  model: string;
  text: string;
  finishReason: "stop" | "length" | "tool_call" | "unknown";
  usage?: ProviderUsage;
}

export interface ProviderAdapter {
  readonly id: ProviderId;
  /** Implementations live server-side and load credentials from secret storage. */
  complete(request: ProviderTaskRequest): Promise<ProviderTaskResult>;
}

export interface ProviderPolicy {
  allowed: boolean;
  reason?: string;
}

const PROVIDERS: readonly ProviderId[] = ["gemini", "qwen", "groq", "openrouter"];
const RETRYABLE_FAILURES: readonly ProviderFailureKind[] = [
  "rate_limit", "unavailable", "timeout"
];

export function validateProviderTask(request: ProviderTaskRequest): ProviderPolicy {
  if (!request || typeof request !== "object") {
    return { allowed: false, reason: "A provider task request is required." };
  }
  if (typeof request.taskId !== "string" || !request.taskId.trim() || request.taskId.length > 128) {
    return { allowed: false, reason: "A valid task ID is required." };
  }
  if (!["mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel", "skeptic"].includes(request.agentId)) {
    return { allowed: false, reason: "Unknown agent." };
  }
  if (!Array.isArray(request.providerPreference) || request.providerPreference.length < 1 ||
      request.providerPreference.length > PROVIDERS.length ||
      request.providerPreference.some((id, index) =>
        !PROVIDERS.includes(id) || request.providerPreference.indexOf(id) !== index)) {
    return { allowed: false, reason: "Provider preference must contain unique supported providers." };
  }
  if (typeof request.model !== "string" || !/^[A-Za-z0-9._:-]{1,100}$/.test(request.model)) {
    return { allowed: false, reason: "Model identifier is invalid." };
  }
  if (!Array.isArray(request.messages) || request.messages.length < 1 || request.messages.length > 40) {
    return { allowed: false, reason: "Message count is outside the allowed range." };
  }
  let totalCharacters = 0;
  for (const message of request.messages) {
    if (!message || !["system", "user", "assistant"].includes(message.role) ||
        typeof message.content !== "string" || !message.content.trim() ||
        message.content.length > 12000) {
      return { allowed: false, reason: "A message has an invalid role or content." };
    }
    totalCharacters += message.content.length;
  }
  if (totalCharacters > 60000) {
    return { allowed: false, reason: "Conversation input exceeds the configured limit." };
  }
  if (!Number.isInteger(request.maxOutputTokens) ||
      request.maxOutputTokens < 64 || request.maxOutputTokens > 8192) {
    return { allowed: false, reason: "Output token limit is outside the allowed range." };
  }
  if (request.temperature !== undefined &&
      (typeof request.temperature !== "number" || !Number.isFinite(request.temperature) ||
       request.temperature < 0 || request.temperature > 2)) {
    return { allowed: false, reason: "Temperature must be between 0 and 2." };
  }
  return { allowed: true };
}

/** Only transient capacity failures may advance to another configured provider. */
export function getFallbackProviders(
  preferred: ProviderId,
  configured: readonly ProviderId[],
  failure: ProviderFailureKind
): ProviderId[] {
  if (!RETRYABLE_FAILURES.includes(failure)) return [];
  const seen = new Set<ProviderId>([preferred]);
  const result: ProviderId[] = [];
  for (const provider of configured) {
    if (PROVIDERS.includes(provider) && !seen.has(provider)) {
      seen.add(provider);
      result.push(provider);
    }
  }
  return result;
}
