import type { AgentId } from "./team.ts";

/** Public operation names mirror the trusted broker allowlist; never accept shell text. */
export type ToolOperation =
  | "apk.inspect"
  | "apk.decompile"
  | "apk.decode_resources"
  | "source.semgrep"
  | "secrets.gitleaks"
  | "filesystem.trivy";

export type ToolRisk = "read-only" | "source-write" | "device-control" | "external-network";
export type ApprovalState = "not-required" | "required" | "granted" | "denied";

export interface ToolRequest {
  requestId: string;
  operation: ToolOperation;
  artifactId: string;
  expectedSha256: string;
  workspaceId: string;
  requestedBy: AgentId;
  risk: ToolRisk;
  approval: ApprovalState;
}

export interface ToolCapability {
  operation: ToolOperation;
  agents: readonly AgentId[];
  risk: ToolRisk;
  description: string;
}

export const TOOL_CAPABILITIES: readonly ToolCapability[] = [
  { operation: "apk.inspect", agents: ["atlas", "forge", "sentinel", "skeptic"], risk: "read-only", description: "Inspect APK metadata and manifest without executing the package." },
  { operation: "apk.decompile", agents: ["atlas", "forge", "sentinel", "skeptic"], risk: "read-only", description: "Decompile an authorized APK in an isolated worker." },
  { operation: "apk.decode_resources", agents: ["atlas", "forge", "pixel", "sentinel", "skeptic"], risk: "read-only", description: "Decode resources and manifest for authorized analysis." },
  { operation: "source.semgrep", agents: ["atlas", "forge", "sentinel", "skeptic"], risk: "read-only", description: "Run bounded static source analysis." },
  { operation: "secrets.gitleaks", agents: ["atlas", "sentinel", "skeptic"], risk: "read-only", description: "Detect possible secrets with redacted output." },
  { operation: "filesystem.trivy", agents: ["atlas", "sentinel", "skeptic"], risk: "read-only", description: "Scan filesystem dependencies and configuration." },
] as const;

export interface ToolDispatchPolicy {
  allowed: boolean;
  reason?: string;
}

/**
 * Client-side planning guard only. The trusted gateway MUST repeat agent, user,
 * workspace, artifact ownership, digest and approval checks server-side.
 */
export function validateToolRequest(request: ToolRequest): ToolDispatchPolicy {
  if (!request || typeof request !== "object") {
    return { allowed: false, reason: "A valid tool request is required." };
  }
  if (typeof request.requestId !== "string" || !request.requestId.trim() ||
      typeof request.artifactId !== "string" || !request.artifactId.trim() ||
      typeof request.workspaceId !== "string" || !request.workspaceId.trim()) {
    return { allowed: false, reason: "Missing request, artifact or workspace identity." };
  }
  if (typeof request.expectedSha256 !== "string" ||
      !/^[a-f0-9]{64}$/i.test(request.expectedSha256)) {
    return { allowed: false, reason: "A SHA-256 digest is required." };
  }
  if (!["not-required", "required", "granted", "denied"].includes(request.approval)) {
    return { allowed: false, reason: "Approval state is invalid." };
  }
  const capability = TOOL_CAPABILITIES.find(item => item.operation === request.operation);
  if (!capability) return { allowed: false, reason: "Operation is not in the tool allowlist." };
  if (!capability.agents.includes(request.requestedBy)) return { allowed: false, reason: "This agent is not allowed to request the operation." };
  if (request.risk !== capability.risk) return { allowed: false, reason: "Requested risk does not match the operation policy." };
  if (request.approval === "denied") return { allowed: false, reason: "Owner approval was denied." };
  if (request.approval === "required") return { allowed: false, reason: "Owner approval is still required." };
  if (request.approval === "granted" && request.risk === "read-only") {
    return { allowed: false, reason: "Read-only operations must not claim an unnecessary approval grant." };
  }
  if (request.risk !== "read-only" && request.approval !== "granted") {
    return { allowed: false, reason: "A non-read-only operation requires explicit owner approval." };
  }
  return { allowed: true };
}
