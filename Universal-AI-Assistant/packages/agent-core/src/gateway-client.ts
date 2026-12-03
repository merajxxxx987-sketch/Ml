import type { AgentId } from "./team.ts";
import type { ProviderId } from "./provider-contract.ts";

export interface AgentGatewaySession {
  /** Private HTTPS gateway URL supplied by trusted app configuration. */
  baseUrl: string;
  /** Short-lived signed user access token. Never use a shared server API key here. */
  accessToken: string;
}


export interface OwnerUnlockResult {
  accessToken: string;
  tokenType: "Bearer";
  expiresIn: number;
  role: "owner";
}

/** Sends the one-time owner command to the private gateway; never stores it. */
export async function unlockOwner(baseUrl: string, command: string): Promise<OwnerUnlockResult> {
  if (typeof baseUrl !== "string" || baseUrl.length > 500 ||
      typeof command !== "string" || !command.trim() || command.length > 256) {
    throw new Error("Owner unlock input is invalid.");
  }
  let parsed: URL;
  try { parsed = new URL(baseUrl); }
  catch { throw new Error("The agent gateway URL is invalid."); }
  const local = parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1";
  if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) {
    throw new Error("The agent gateway must use HTTPS outside local development.");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("The agent gateway URL contains unsupported components.");
  }
  const { response, raw } = await withRequestTimeout(20000, undefined, async signal => {
    const response = await fetch(baseUrl.replace(/\/+$/, "") + "/v1/admin/unlock", {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ command }),
      signal
    });
    return { response, raw: await response.text() };
  });
  let payload: unknown = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { /* sanitized below */ }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload &&
      typeof (payload as {detail?:unknown}).detail === "string"
      ? (payload as {detail:string}).detail : "Owner unlock failed.";
    throw new Error(detail);
  }
  const result = payload as Partial<OwnerUnlockResult>;
  if (typeof result.accessToken !== "string" || result.accessToken.length < 32 ||
      result.tokenType !== "Bearer" || result.role !== "owner" ||
      typeof result.expiresIn !== "number" || result.expiresIn < 300 || result.expiresIn > 3600) {
    throw new Error("Owner gateway returned an invalid session.");
  }
  return result as OwnerUnlockResult;
}


export interface WorkerToolAvailability {
  toolId: string;
  availability: "available" | "missing";
  version: string | null;
  checkedAt: string | null;
}
export interface WorkerToolProbe {
  configured: boolean;
  tools: Record<string, WorkerToolAvailability>;
  checkedAt: string | null;
  source: "authenticated-private-worker-probe";
}
export function fetchWorkerToolProbe(session: AgentGatewaySession): Promise<WorkerToolProbe> {
  return requestJson<WorkerToolProbe>(session, "/v1/tools/probe", {method:"GET"});
}

export interface GitHubBridgeStatus {
  configured: boolean;
  repository: string;
  private: boolean;
  defaultBranch: string;
  workingBranch: string;
  writeTarget: "feature-branch-only";
}
export type GitHubProposalStatus = "pending" | "approving" | "approved" | "rejected" | "expired" | "conflict" | "failed";
export interface GitHubChangeProposal {
  proposalId: string;
  path: string;
  contentSha256: string;
  message: string;
  status: GitHubProposalStatus;
  createdAt: string;
  expiresAt: string;
  commitSha?: string | null;
}
export interface GitHubChangeProposalDetail extends GitHubChangeProposal {
  content: string;
  baseSha: string | null;
  previewedAt?: string | null;
}
export interface GitHubProposalCreate {
  proposalId: string;
  path: string;
  contentSha256: string;
  baseSha: string | null;
  status: "pending";
  createdAt: string;
  expiresAt: string;
  preview: string;
}
export interface AgentProposalRequest {
  taskId: string;
  path: string;
  goal: string;
  maxOutputTokens?: number;
}
export interface AgentProposalResponse {
  proposal: GitHubProposalCreate;
  baseSha: string | null;
  requiresOwnerApproval: true;
}
export function createAgentGitHubProposal(
  session: AgentGatewaySession,
  agentId: Extract<AgentId, "atlas" | "forge" | "sentinel">,
  request: AgentProposalRequest,
  signal?: AbortSignal
): Promise<AgentProposalResponse> {
  if (!request || typeof request.taskId !== "string" ||
      !/^[A-Za-z0-9_.:-]{1,128}$/.test(request.taskId) ||
      typeof request.path !== "string" ||
      !request.path.startsWith("Universal-AI-Assistant/") ||
      request.path.includes("..") || request.path.startsWith("/") ||
      typeof request.goal !== "string" || !request.goal.trim() || request.goal.length > 2500 ||
      (request.maxOutputTokens !== undefined &&
        (!Number.isInteger(request.maxOutputTokens) || request.maxOutputTokens < 256 || request.maxOutputTokens > 8192))) {
    throw new Error("AI proposal request is invalid.");
  }
  return requestJson<AgentProposalResponse>(
    session,
    "/v1/agents/" + encodeURIComponent(agentId) + "/propose",
    {
      method: "POST",
      signal,
      body: JSON.stringify({
        taskId: request.taskId,
        path: request.path,
        goal: request.goal,
        maxOutputTokens: request.maxOutputTokens ?? 8192
      })
    },
    120000
  ).then(result => {
    if (!result || result.requiresOwnerApproval !== true || !result.proposal ||
        result.proposal.status !== "pending" ||
        !/^[0-9a-f]{32}$/.test(result.proposal.proposalId) ||
        result.proposal.path !== request.path) {
      throw new Error("Gateway returned an invalid owner-review proposal.");
    }
    return result;
  });
}

export function createGitHubChangeProposal(
  session: AgentGatewaySession, path: string, content: string, message: string
): Promise<GitHubProposalCreate> {
  if (typeof path !== "string" || !path.startsWith("Universal-AI-Assistant/") ||
      typeof content !== "string" || content.length > 64000 ||
      typeof message !== "string" || !message.trim() || message.length > 160) {
    throw new Error("GitHub change proposal is invalid.");
  }
  return requestJson<GitHubProposalCreate>(session, "/v1/github/file", {
    method: "PUT", body: JSON.stringify({path, content, message})
  });
}
export function listGitHubChangeProposals(session: AgentGatewaySession): Promise<{proposals: GitHubChangeProposal[]}> {
  return requestJson<{proposals: GitHubChangeProposal[]}>(session, "/v1/github/proposals", {method: "GET"});
}
export function getGitHubChangeProposal(
  session: AgentGatewaySession, proposalId: string
): Promise<GitHubChangeProposalDetail> {
  if (!/^[0-9a-f]{32}$/.test(proposalId)) throw new Error("GitHub proposal ID is invalid.");
  return requestJson<GitHubChangeProposalDetail>(session, "/v1/github/proposals/" + proposalId, {method: "GET"});
}
export function approveGitHubChangeProposal(
  session: AgentGatewaySession, proposalId: string
): Promise<{proposalId: string; status: "approved"; commitSha: string | null; path: string; branch: string}> {
  if (!/^[0-9a-f]{32}$/.test(proposalId)) throw new Error("GitHub proposal ID is invalid.");
  return requestJson<{proposalId: string; status: "approved"; commitSha: string | null; path: string; branch: string}>(session, "/v1/github/proposals/" + proposalId + "/approve", {method: "POST", body: "{}"});
}
export function rejectGitHubChangeProposal(
  session: AgentGatewaySession, proposalId: string
): Promise<{proposalId: string; status: "rejected"}> {
  if (!/^[0-9a-f]{32}$/.test(proposalId)) throw new Error("GitHub proposal ID is invalid.");
  return requestJson<{proposalId: string; status: "rejected"}>(session, "/v1/github/proposals/" + proposalId + "/reject", {method: "POST", body: "{}"});
}

export interface GitHubBuildDispatch {
  accepted: boolean;
  repository: string;
  branch: string;
  workflow: string;
}
export interface GitHubBuildStatus {
  id: number;
  status: string;
  conclusion: string | null;
  branch: string;
  commit: string;
  jobs: Array<{name: string; status: string; conclusion: string | null}>;
  artifacts: Array<{id: number; name: string; size: number; expired: boolean; expiresAt: string}>;
}

export function fetchGitHubBridgeStatus(session: AgentGatewaySession): Promise<GitHubBridgeStatus> {
  return requestJson<GitHubBridgeStatus>(session, "/v1/github/status", { method: "GET" });
}
export function dispatchGitHubBuild(session: AgentGatewaySession): Promise<GitHubBuildDispatch> {
  return requestJson<GitHubBuildDispatch>(session, "/v1/github/build", { method: "POST", body: "{}" });
}

export interface LatestGitHubBuild {
  latest: GitHubBuildStatus | null;
  branch: string;
}
export function fetchLatestGitHubBuild(session: AgentGatewaySession): Promise<LatestGitHubBuild> {
  return requestJson<LatestGitHubBuild>(session, "/v1/github/builds/latest", { method: "GET" });
}

export function fetchGitHubBuildStatus(session: AgentGatewaySession, runId: number): Promise<GitHubBuildStatus> {
  if (!Number.isSafeInteger(runId) || runId <= 0) throw new Error("GitHub workflow run ID is invalid.");
  return requestJson<GitHubBuildStatus>(session, "/v1/github/builds/" + String(runId), { method: "GET" });
}

export interface ProviderRateLimit {
  provider: ProviderId;
  limited: boolean;
  retryAt: string | null;
  retryAfterSeconds: number | null;
  resetKnown: boolean;
  checkedAt: string;
}
export interface ProviderRateLimitsResponse {
  rateLimits: ProviderRateLimit[];
  timeZone: "UTC";
  source: "provider-response-metadata-only";
}
export function fetchProviderRateLimits(session: AgentGatewaySession): Promise<ProviderRateLimitsResponse> {
  return requestJson<ProviderRateLimitsResponse>(session, "/v1/providers/limits", { method: "GET" });
}

export interface ProviderConfigurationStatus {
  providers: Record<ProviderId, { configured: boolean; eligible: boolean }>;
  freeOnly: boolean;
  freeTierDataSharingAllowed: boolean;
  privacyNotice: string;
  credentialStorage: "server-environment-only";
}
export function fetchProviderConfigurationStatus(session: AgentGatewaySession): Promise<ProviderConfigurationStatus> {
  return requestJson<ProviderConfigurationStatus>(session, "/v1/providers/status", { method: "GET" });
}

export interface OwnerPasskeyStatus {
  configured: boolean;
  registeredPasskeys: number;
  maximumPasskeys: number;
  passwordless: boolean;
}
interface PasskeyOptionsResponse {
  challengeId: string;
  options: Record<string, unknown>;
}
function publicGatewayEndpoint(baseUrl: string, path: string): string {
  if (typeof baseUrl !== "string" || baseUrl.length > 500) throw new Error("The agent gateway URL is invalid.");
  let parsed: URL;
  try { parsed = new URL(baseUrl); } catch { throw new Error("The agent gateway URL is invalid."); }
  const local = parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1";
  if (parsed.protocol !== "https:" && !(local && parsed.protocol === "http:")) {
    throw new Error("Passkey login requires the private HTTPS gateway.");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) throw new Error("The agent gateway URL contains unsupported components.");
  return baseUrl.replace(/\/+$/, "") + path;
}
async function publicPasskeyRequest<T>(baseUrl: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(publicGatewayEndpoint(baseUrl, path), {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  });
  const raw = await response.text();
  let payload: unknown = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { /* sanitized below */ }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload &&
      typeof (payload as {detail?:unknown}).detail === "string"
      ? (payload as {detail:string}).detail : "Passkey request failed.";
    throw new Error(detail);
  }
  return payload as T;
}
export async function fetchOwnerPasskeyStatus(session: AgentGatewaySession): Promise<OwnerPasskeyStatus> {
  return requestJson<OwnerPasskeyStatus>(session, "/v1/admin/passkeys/status", { method: "GET" });
}
export async function registerOwnerPasskey(session: AgentGatewaySession): Promise<OwnerPasskeyStatus> {
  const Passkeys = await import("react-native-passkeys");
  if (!Passkeys.isSupported()) throw new Error("This device does not currently support the native passkey service.");
  const start = await requestJson<PasskeyOptionsResponse>(session, "/v1/admin/passkeys/registration/options", { method: "POST", body: "{}" });
  const credential = await Passkeys.create(start.options as Parameters<typeof Passkeys.create>[0]);
  if (!credential) throw new Error("Passkey creation was cancelled.");
  const serializable = JSON.parse(JSON.stringify(credential)) as Record<string, unknown>;
  const result = await requestJson<OwnerPasskeyStatus>(session, "/v1/admin/passkeys/registration/verify", {
    method: "POST", body: JSON.stringify({ challengeId: start.challengeId, credential: serializable })
  });
  return result;
}
export async function authenticateOwnerWithPasskey(baseUrl: string): Promise<OwnerUnlockResult> {
  const Passkeys = await import("react-native-passkeys");
  if (!Passkeys.isSupported()) throw new Error("This device does not currently support the native passkey service.");
  const start = await publicPasskeyRequest<PasskeyOptionsResponse>(baseUrl, "/v1/admin/passkeys/authentication/options");
  const credential = await Passkeys.get(start.options as Parameters<typeof Passkeys.get>[0]);
  if (!credential) throw new Error("Passkey authentication was cancelled.");
  const serializable = JSON.parse(JSON.stringify(credential)) as Record<string, unknown>;
  const result = await publicPasskeyRequest<OwnerUnlockResult>(baseUrl, "/v1/admin/passkeys/authentication/verify", {
    challengeId: start.challengeId, credential: serializable
  });
  if (typeof result.accessToken !== "string" || result.accessToken.length < 32 ||
      result.tokenType !== "Bearer" || result.role !== "owner" ||
      typeof result.expiresIn !== "number" || result.expiresIn < 300 || result.expiresIn > 3600) {
    throw new Error("Passkey gateway returned an invalid owner session.");
  }
  return result;
}


export function revokeOwnerSession(session: AgentGatewaySession): Promise<{revoked:boolean}> {
  return requestJson<{revoked:boolean}>(session, "/v1/admin/session/logout", {
    method: "POST", body: "{}"
  });
}

export interface DeviceLockChallenge {
  challengeId: string;
  deviceId: string;
  message: string;
  expiresIn: number;
}

export interface DeviceLockRegistrationResult {
  registered: boolean;
  deviceId: string;
  maximumDevices: number;
}

export function createDeviceLockRegistrationChallenge(
  session: AgentGatewaySession, deviceId: string
): Promise<DeviceLockChallenge> {
  if (!/^[a-f0-9]{32}$/.test(deviceId)) throw new Error("Device identifier is invalid.");
  return requestJson<DeviceLockChallenge>(session, "/v1/admin/device-lock/registration/challenge", {
    method: "POST", body: JSON.stringify({deviceId})
  });
}

export function verifyDeviceLockRegistration(
  session: AgentGatewaySession,
  input: {deviceId: string; challengeId: string; publicKey: string; signature: string}
): Promise<DeviceLockRegistrationResult> {
  if (!/^[a-f0-9]{32}$/.test(input.deviceId) || !/^[a-f0-9]{32}$/.test(input.challengeId) ||
      typeof input.publicKey !== "string" || input.publicKey.length > 4096 ||
      typeof input.signature !== "string" || input.signature.length > 1024) {
    throw new Error("Device registration proof is invalid.");
  }
  return requestJson<DeviceLockRegistrationResult>(session, "/v1/admin/device-lock/registration/verify", {
    method: "POST", body: JSON.stringify({
      deviceId: input.deviceId, challengeId: input.challengeId,
      publicKey: input.publicKey, signature: input.signature
    })
  });
}

async function publicDeviceLockRequest<T>(baseUrl: string, path: string, body: unknown): Promise<T> {
  const response = await fetch(publicGatewayEndpoint(baseUrl, path), {
    method: "POST",
    headers: {Accept: "application/json", "Content-Type": "application/json"},
    body: JSON.stringify(body)
  });
  const raw = await response.text();
  let payload: unknown = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { /* sanitized below */ }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload &&
      typeof (payload as {detail?:unknown}).detail === "string"
      ? (payload as {detail:string}).detail : "Device authentication request failed.";
    throw new Error(detail);
  }
  return payload as T;
}

export function createDeviceLockAuthenticationChallenge(
  baseUrl: string, deviceId: string
): Promise<DeviceLockChallenge> {
  if (!/^[a-f0-9]{32}$/.test(deviceId)) throw new Error("Device identifier is invalid.");
  return publicDeviceLockRequest<DeviceLockChallenge>(
    baseUrl, "/v1/admin/device-lock/authentication/challenge", {deviceId}
  );
}

export async function authenticateOwnerWithDeviceLock(
  baseUrl: string, input: {deviceId: string; challengeId: string; signature: string}
): Promise<OwnerUnlockResult> {
  if (!/^[a-f0-9]{32}$/.test(input.deviceId) || !/^[a-f0-9]{32}$/.test(input.challengeId) ||
      typeof input.signature !== "string" || input.signature.length > 1024) {
    throw new Error("Device authentication proof is invalid.");
  }
  const result = await publicDeviceLockRequest<OwnerUnlockResult>(
    baseUrl, "/v1/admin/device-lock/authentication/verify", input
  );
  if (typeof result.accessToken !== "string" || result.accessToken.length < 32 ||
      result.tokenType !== "Bearer" || result.role !== "owner" ||
      typeof result.expiresIn !== "number" || result.expiresIn < 300 || result.expiresIn > 3600) {
    throw new Error("Device-lock gateway returned an invalid owner session.");
  }
  return result;
}

export interface ToolAuditEvent {
  eventId: string;
  taskId: string;
  agentId: string;
  eventType: string;
  operation: string | null;
  jobId: string | null;
  status: string;
  createdAt: number;
  metadata: Record<string, unknown>;
}

export interface ToolAuditResponse {
  events: ToolAuditEvent[];
  retentionDays: number;
}

export function fetchToolAudit(
  session: AgentGatewaySession,
  limit = 50,
  taskId?: string
): Promise<ToolAuditResponse> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 200) {
    throw new Error("Audit limit must be between 1 and 200.");
  }
  const query = new URLSearchParams({ limit: String(limit) });
  if (taskId !== undefined) {
    if (!/^[A-Za-z0-9_.:-]{1,128}$/.test(taskId)) {
      throw new Error("Invalid task identifier.");
    }
    query.set("task_id", taskId);
  }
  return requestJson<ToolAuditResponse>(session, "/v1/admin/tool-audit?" + query.toString(), { method: "GET" });
}

export async function cancelAgentToolJob(
  session: AgentGatewaySession,
  jobId: string
): Promise<{ jobId: string; status: string; cancelled: boolean }> {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(jobId)) {
    throw new Error("Invalid worker job identifier.");
  }
  const result = await requestJson<{ jobId: string; status: string; cancelled: boolean }>(
    session,
    "/v1/admin/tools/jobs/" + encodeURIComponent(jobId) + "/cancel",
    { method: "POST" }
  );
  if (result.jobId !== jobId || typeof result.status !== "string" ||
      typeof result.cancelled !== "boolean") {
    throw new Error("Gateway returned an invalid cancellation result.");
  }
  return result;
}


export type ArtifactKind = "apk" | "source_archive";
export type ArtifactStatus = "quarantined" | "approved" | "rejected";
export type ArtifactJobOperation =
  | "apk.inspect" | "apk.decompile" | "apk.decode_resources"
  | "source.semgrep" | "secrets.gitleaks" | "filesystem.trivy";
export interface OwnedArtifact {
  artifactId: string;
  kind: ArtifactKind;
  originalName: string;
  sizeBytes: number;
  sha256: string;
  status: ArtifactStatus;
  createdAt: string;
  expiresAt: string;
}
export interface BrokerArtifactJob {
  jobId: string;
  operation: ArtifactJobOperation;
  artifactId: string;
  inputSha256: string;
  status: "queued" | "leased" | "running" | "succeeded" | "failed" | "cancelled";
  attempt: number;
  createdAt: string;
  updatedAt: string;
  result: Record<string, unknown> | null;
  errorCode: string | null;
}

async function artifactResponse<T>(response: Response): Promise<T> {
  const raw = await response.text();
  let payload: unknown = {};
  try { payload = raw ? JSON.parse(raw) : {}; } catch { /* sanitized below */ }
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload &&
      typeof (payload as {detail?:unknown}).detail === "string"
      ? (payload as {detail:string}).detail : "Artifact request failed.";
    throw new Error(detail);
  }
  return payload as T;
}

export async function uploadQuarantinedArtifact(
  session: AgentGatewaySession, kind: ArtifactKind, filename: string, body: Blob
): Promise<OwnedArtifact> {
  const suffix = kind === "apk" ? ".apk" : ".zip";
  if (typeof filename !== "string" || filename.length > 255 ||
      !filename.toLowerCase().endsWith(suffix) || !(body instanceof Blob) ||
      body.size <= 0 || body.size > (kind === "apk" ? 512 : 1024) * 1024 * 1024) {
    throw new Error("Selected artifact is invalid or exceeds the upload limit.");
  }
  const query = new URLSearchParams({kind, filename});
  const response = await fetch(endpoint(session, "/v1/admin/artifacts?" + query.toString()), {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/octet-stream",
      Authorization: "Bearer " + session.accessToken
    },
    body
  });
  const artifact = await artifactResponse<OwnedArtifact>(response);
  if (!artifact.artifactId || artifact.kind !== kind || artifact.status !== "quarantined" ||
      artifact.sha256?.length !== 64 || artifact.sizeBytes !== body.size) {
    throw new Error("Gateway returned invalid artifact metadata.");
  }
  return artifact;
}

export interface ArtifactScanResult {
  artifactId: string;
  status: "approved" | "rejected";
  sha256: string;
  scanner: {engine: string; version: string};
  scanJobId: string;
}
export async function scanQuarantinedArtifact(
  session: AgentGatewaySession, artifactId: string
): Promise<ArtifactScanResult> {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(artifactId)) throw new Error("Artifact identifier is invalid.");
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 22 * 60 * 1000);
  let result: ArtifactScanResult;
  try {
    result = await requestJson<ArtifactScanResult>(
      session, "/v1/admin/artifacts/" + encodeURIComponent(artifactId) + "/scan",
      {method:"POST", signal:controller.signal}
    );
  } finally {
    clearTimeout(timeout);
  }
  if (result.artifactId !== artifactId || !["approved", "rejected"].includes(result.status)) {
    throw new Error("Gateway returned an invalid scan result.");
  }
  return result;
}

export async function createArtifactJob(
  session: AgentGatewaySession, artifactId: string, operation: ArtifactJobOperation
): Promise<BrokerArtifactJob> {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(artifactId)) throw new Error("Artifact identifier is invalid.");
  const retryNonce = Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12);
  const idempotencyKey = "mobile-" + artifactId.replace(/-/g, "") + "-" +
    operation.replace(/[^a-z.]/g, "") + "-" + retryNonce;
  const result = await requestJson<BrokerArtifactJob>(
    session, "/v1/admin/artifacts/" + encodeURIComponent(artifactId) + "/jobs",
    {method:"POST", body:JSON.stringify({operation,idempotencyKey})}
  );
  if (result.artifactId !== artifactId || result.operation !== operation || !result.jobId) {
    throw new Error("Gateway returned an invalid broker job.");
  }
  return result;
}

export async function fetchBrokerArtifactJob(
  session: AgentGatewaySession, jobId: string
): Promise<BrokerArtifactJob> {
  if (!/^[0-9a-f-]{36}$/i.test(jobId)) throw new Error("Job identifier is invalid.");
  const result = await requestJson<BrokerArtifactJob>(
    session, "/v1/admin/jobs/" + encodeURIComponent(jobId), {method:"GET"}
  );
  if (result.jobId !== jobId) throw new Error("Gateway returned a different job.");
  return result;
}

export function getOwnedArtifactDownloadRequest(
  session: AgentGatewaySession, artifactId: string
): {url: string; headers: Record<string,string>} {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(artifactId)) throw new Error("Artifact identifier is invalid.");
  return {
    url: endpoint(session, "/v1/admin/artifacts/" + encodeURIComponent(artifactId) + "/download"),
    headers: {
      Accept: "application/octet-stream, application/zip",
      Authorization: "Bearer " + session.accessToken
    }
  };
}

export async function deleteOwnedArtifact(
  session: AgentGatewaySession, artifactId: string
): Promise<{artifactId: string; deleted: boolean}> {
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(artifactId)) {
    throw new Error("Artifact identifier is invalid.");
  }
  const result = await requestJson<{artifactId: string; deleted: boolean}>(
    session, "/v1/admin/artifacts/" + encodeURIComponent(artifactId), {method:"DELETE"}
  );
  if (result.artifactId !== artifactId || result.deleted !== true) {
    throw new Error("Gateway did not confirm artifact deletion.");
  }
  return result;
}

export async function fetchOwnedArtifacts(
  session: AgentGatewaySession, limit = 50
): Promise<{artifacts: OwnedArtifact[]}> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) throw new Error("Artifact history limit is invalid.");
  return requestJson<{artifacts: OwnedArtifact[]}>(session, "/v1/admin/artifacts?limit=" + limit, {method:"GET"});
}

export async function fetchBrokerJobs(
  session: AgentGatewaySession, limit = 50
): Promise<{jobs: BrokerArtifactJob[]}> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) throw new Error("Job history limit is invalid.");
  return requestJson<{jobs: BrokerArtifactJob[]}>(session, "/v1/admin/jobs?limit=" + limit, {method:"GET"});
}

export async function cancelBrokerArtifactJob(
  session: AgentGatewaySession, jobId: string
): Promise<BrokerArtifactJob> {
  if (!/^[0-9a-f-]{36}$/i.test(jobId)) throw new Error("Job identifier is invalid.");
  const result = await requestJson<BrokerArtifactJob>(
    session, "/v1/admin/jobs/" + encodeURIComponent(jobId) + "/cancel", {method:"POST"}
  );
  if (result.jobId !== jobId) throw new Error("Gateway returned a different job.");
  return result;
}

export interface AgentGatewayMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AgentGatewayRunRequest {
  taskId: string;
  artifactId?: string;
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
  toolCalls?: {operation: string; jobId: string; status: string}[];
  usage?: { inputTokens?: number; outputTokens?: number };
}

export interface AgentTeamTaskInput {
  id: string;
  title: string;
  description: string;
  assignedTo: AgentId;
  dependsOn?: readonly string[];
}
export interface AgentTeamRunRequest {
  goal: string;
  tasks: readonly AgentTeamTaskInput[];
  requireIndependentReview?: boolean;
  artifactId?: string;
  projectId?: string;
  maxOutputTokens?: number;
}
export interface AgentTeamExecution {
  taskId: string;
  agentId: AgentId;
  status: "completed" | "failed" | "blocked";
  summary?: string;
  error?: string;
}
export interface AgentTeamRunResult {
  teamId: string;
  accepted: boolean;
  goal: string;
  executions: AgentTeamExecution[];
  reviewStatus: "not-required" | "pending" | "passed" | "changes-requested" | "failed";
  review: {agentId: "skeptic"; approved?: boolean; summary?: string; findings?: string[]; error?: string} | null;
  completed: number;
  total: number;
}

const TEAM_AGENT_IDS: readonly AgentId[] = [
  "mira", "scout", "echo", "verity", "atlas", "pixel", "forge", "sentinel", "skeptic"
];

export interface AgentTeamRunEvent {
  eventType: string;
  payload: Record<string, unknown>;
  createdAt: string;
}
function validateTeamRunStatus(status: AgentTeamRunStatus, expectedRunId: string): AgentTeamRunStatus {
  const validStatuses = ["queued","running","cancel_requested","completed","failed","cancelled","interrupted"];
  if (!status || typeof status !== "object" || status.runId !== expectedRunId ||
      typeof status.goal !== "string" || !status.goal.trim() || status.goal.length > 2000 ||
      !validStatuses.includes(status.status) ||
      !(status.currentTaskId === null || (typeof status.currentTaskId === "string" && status.currentTaskId.length <= 128)) ||
      !(status.errorCode === null || (typeof status.errorCode === "string" && status.errorCode.length <= 100)) ||
      typeof status.createdAt !== "string" || status.createdAt.length > 64 ||
      typeof status.updatedAt !== "string" || status.updatedAt.length > 64 ||
      !(status.report === null || (typeof status.report === "object" && !Array.isArray(status.report)))) {
    throw new Error("Gateway returned an invalid team run status.");
  }
  if (status.events !== undefined && (!Array.isArray(status.events) || status.events.length > 200 ||
      status.events.some(event => {
        if (!event || typeof event !== "object" ||
            typeof event.eventType !== "string" || !/^[A-Za-z0-9_.:-]{1,100}$/.test(event.eventType) ||
            typeof event.createdAt !== "string" || event.createdAt.length > 64 ||
            !event.payload || typeof event.payload !== "object" || Array.isArray(event.payload)) return true;
        try { return Object.keys(event.payload).length > 32 || JSON.stringify(event.payload).length > 16384; }
        catch { return true; }
      }))) {
    throw new Error("Gateway returned invalid or oversized team progress events.");
  }
  return status;
}

export async function fetchRemoteTeamRun(
  session: AgentGatewaySession, runId: string
): Promise<AgentTeamRunStatus> {
  if (!/^[0-9a-f]{32}$/.test(runId)) throw new Error("Team run identifier is invalid.");
  const status = await requestJson<AgentTeamRunStatus>(session, "/v1/teams/" + runId + "/events", {method:"GET"});
  return validateTeamRunStatus(status, runId);
}
export interface AgentTeamRunStatus {
  runId: string;
  goal: string;
  status: "queued" | "running" | "cancel_requested" | "completed" | "failed" | "cancelled" | "interrupted";
  currentTaskId: string | null;
  events?: AgentTeamRunEvent[];
  report: Omit<AgentTeamRunResult, "teamId"> | null;
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}
export interface AgentTeamRunSummary {
  runId: string;
  goal: string;
  status: "queued" | "running" | "cancel_requested" | "completed" | "failed" | "cancelled" | "interrupted";
  currentTaskId: string | null;
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}
export function listRemoteTeamRuns(
  session: AgentGatewaySession, limit = 20
): Promise<{runs:AgentTeamRunSummary[]}> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 50) {
    throw new Error("Team history limit is invalid.");
  }
  return requestJson(session, "/v1/teams?limit=" + String(limit), {method:"GET"});
}
export async function cancelRemoteTeamRun(
  session: AgentGatewaySession, runId: string
): Promise<{runId:string;status:string;cancelled:boolean}> {
  if (!/^[0-9a-f]{32}$/.test(runId)) throw new Error("Team run identifier is invalid.");
  return requestJson(session, "/v1/teams/" + runId + "/cancel", {method:"POST",body:"{}"});
}
function waitForTeamPoll(milliseconds: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve,reject) => {
    if (signal?.aborted) { reject(new Error("Team request was cancelled.")); return; }
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, milliseconds);
    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      reject(new Error("Team request was cancelled."));
    };
    signal?.addEventListener("abort", onAbort, {once:true});
  });
}

export async function runRemoteTeam(
  session: AgentGatewaySession,
  request: AgentTeamRunRequest,
  signal?: AbortSignal,
  onProgress?: (status: AgentTeamRunStatus) => void,
  onAccepted?: (runId: string) => void
): Promise<AgentTeamRunResult> {
  if (!request || typeof request.goal !== "string" || !request.goal.trim() ||
      request.goal.length > 2000 || !Array.isArray(request.tasks) ||
      request.tasks.length < 1 || request.tasks.length > 8) {
    throw new Error("Agent team request is invalid or outside the allowed limits.");
  }
  const ids = new Set<string>();
  for (const task of request.tasks) {
    if (!task || typeof task.id !== "string" || !/^[A-Za-z0-9_.:-]{1,128}$/.test(task.id) ||
        ids.has(task.id) || typeof task.title !== "string" || !task.title.trim() ||
        task.title.length > 200 || typeof task.description !== "string" ||
        !task.description.trim() || task.description.length > 4000 ||
        !TEAM_AGENT_IDS.includes(task.assignedTo) ||
        (task.dependsOn !== undefined && (!Array.isArray(task.dependsOn) ||
          task.dependsOn.length > 8 || task.dependsOn.some((dep: unknown) => typeof dep !== "string") ||
          new Set(task.dependsOn).size !== task.dependsOn.length))) {
      throw new Error("An agent team task is invalid.");
    }
    ids.add(task.id);
  }
  for (const task of request.tasks) {
    if ((task.dependsOn ?? []).some((dep: string) => !ids.has(dep) || dep === task.id)) {
      throw new Error("Agent team dependencies are invalid.");
    }
  }
  const requireReview = request.requireIndependentReview ?? true;
  if (typeof requireReview !== "boolean" ||
      (requireReview && request.tasks.some(task => task.assignedTo === "skeptic"))) {
    throw new Error("Independent review must use a separate Skeptic agent.");
  }
  if (request.artifactId !== undefined && !/^[0-9a-f-]{36}$/i.test(request.artifactId)) {
    throw new Error("Attached artifact identifier is invalid.");
  }
  if (request.maxOutputTokens !== undefined &&
      (!Number.isInteger(request.maxOutputTokens) || request.maxOutputTokens < 64 || request.maxOutputTokens > 8192)) {
    throw new Error("Agent team output-token limit is invalid.");
  }

  const accepted = await requestJson<{runId:string;status:string;accepted:boolean}>(
    session, "/v1/teams/run", {
      method:"POST",
      signal,
      body:JSON.stringify({
        goal:request.goal, tasks:request.tasks, requireIndependentReview:requireReview,
        ...(request.artifactId?{artifactId:request.artifactId}:{}),
        ...(request.projectId?{projectId:request.projectId}:{}),
        maxOutputTokens:request.maxOutputTokens??1024
      })
    }
  );
  if (!accepted || accepted.accepted !== true || !/^[0-9a-f]{32}$/.test(accepted.runId)) {
    throw new Error("Gateway returned an invalid team run acknowledgement.");
  }
  onAccepted?.(accepted.runId);

  const cancelOnAbort = () => {
    void cancelRemoteTeamRun(session, accepted.runId).catch(() => undefined);
  };
  signal?.addEventListener("abort", cancelOnAbort, {once:true});
  try {
    while (true) {
      if (signal?.aborted) throw new Error("Team request was cancelled.");
      const status = await requestJson<AgentTeamRunStatus>(
        session, "/v1/teams/" + accepted.runId + "/events", {method:"GET",signal}
      );
      validateTeamRunStatus(status, accepted.runId);
      onProgress?.(status);
      if (status.status === "completed") {
        const report = status.report;
        if (!report || !Array.isArray(report.executions) ||
            report.executions.length !== request.tasks.length ||
            typeof report.completed !== "number" || report.total !== request.tasks.length ||
            !["not-required","pending","passed","changes-requested","failed"].includes(report.reviewStatus)) {
          throw new Error("Gateway returned an invalid completed team report.");
        }
        return {...report,teamId:accepted.runId};
      }
      if (status.status === "cancelled" || status.status === "cancel_requested") {
        throw new Error("Team run was cancelled.");
      }
      if (status.status === "failed" || status.status === "interrupted") {
        throw new Error("Team run did not complete: " + (status.errorCode ?? status.status));
      }
      await waitForTeamPoll(1500,signal);
    }
  } catch (error) {
    if (signal?.aborted) cancelOnAbort();
    throw error;
  } finally {
    signal?.removeEventListener("abort",cancelOnAbort);
  }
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

async function withRequestTimeout<T>(
  timeoutMs: number,
  externalSignal: AbortSignal | null | undefined,
  operation: (signal: AbortSignal) => Promise<T>
): Promise<T> {
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1000 || timeoutMs > 180000) {
    throw new Error("Gateway request timeout is invalid.");
  }
  if (externalSignal?.aborted) throw new Error("Agent gateway request was cancelled.");
  const controller = new AbortController();
  let timedOut = false;
  const onAbort = () => controller.abort();
  externalSignal?.addEventListener("abort", onAbort, { once: true });
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    return await operation(controller.signal);
  } catch (error) {
    if (timedOut) throw new Error("Agent gateway request timed out.");
    if (externalSignal?.aborted) throw new Error("Agent gateway request was cancelled.");
    throw error;
  } finally {
    clearTimeout(timer);
    externalSignal?.removeEventListener("abort", onAbort);
  }
}

async function requestJson<T>(
  session: AgentGatewaySession,
  path: string,
  init?: RequestInit,
  timeoutMs = 30000
): Promise<T> {
  const { signal: externalSignal, ...requestInit } = init ?? {};
  return withRequestTimeout(timeoutMs, externalSignal, async signal => {
    const response = await fetch(endpoint(session, path), {
      ...requestInit,
      signal,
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
  });
}

export interface ChatConversationMessage {
  role: "user" | "assistant";
  content: string;
  agentId?: AgentId;
}
export interface RemoteConversationSummary {
  conversationId: string;
  title: string;
  agentId: AgentId;
  messageCount: number;
  createdAt: string;
  updatedAt: string;
}
export interface RemoteConversation extends Omit<RemoteConversationSummary, "messageCount"> {
  messages: ChatConversationMessage[];
}
export interface RemoteConversationWrite {
  title: string;
  agentId: AgentId;
  messages: ChatConversationMessage[];
}
export function listRemoteConversations(
  session: AgentGatewaySession, limit = 50
): Promise<{conversations: RemoteConversationSummary[]}> {
  if (!Number.isInteger(limit) || limit < 1 || limit > 50) throw new Error("Conversation history limit is invalid.");
  return requestJson(session, "/v1/conversations?limit=" + limit, {method:"GET"});
}
export function fetchRemoteConversation(
  session: AgentGatewaySession, conversationId: string
): Promise<RemoteConversation> {
  if (!/^[0-9a-f]{32}$/.test(conversationId)) throw new Error("Conversation identifier is invalid.");
  return requestJson(session, "/v1/conversations/" + conversationId, {method:"GET"});
}
export function createRemoteConversation(
  session: AgentGatewaySession, payload: RemoteConversationWrite
): Promise<RemoteConversation> {
  return requestJson(session, "/v1/conversations", {method:"POST", body:JSON.stringify(payload)});
}
export function updateRemoteConversation(
  session: AgentGatewaySession, conversationId: string, payload: RemoteConversationWrite
): Promise<RemoteConversation> {
  if (!/^[0-9a-f]{32}$/.test(conversationId)) throw new Error("Conversation identifier is invalid.");
  return requestJson(session, "/v1/conversations/" + conversationId, {method:"PUT", body:JSON.stringify(payload)});
}
export function deleteRemoteConversation(
  session: AgentGatewaySession, conversationId: string
): Promise<{deleted:boolean}> {
  if (!/^[0-9a-f]{32}$/.test(conversationId)) throw new Error("Conversation identifier is invalid.");
  return requestJson(session, "/v1/conversations/" + conversationId, {method:"DELETE"});
}

export interface RemoteAgentConfig {
  agentId: AgentId;
  enabled: boolean;
  customInstructions: string;
  providerPreference: ProviderId[];
  updatedAt: string | null;
}
export function listRemoteAgentConfigs(
  session: AgentGatewaySession
): Promise<{agents: RemoteAgentConfig[]}> {
  return requestJson(session, "/v1/admin/agents/config", {method:"GET"});
}
export function updateRemoteAgentConfig(
  session: AgentGatewaySession,
  agentId: AgentId,
  config: Pick<RemoteAgentConfig, "enabled" | "customInstructions" | "providerPreference">
): Promise<RemoteAgentConfig> {
  if (!/^[a-z]+$/.test(agentId) || typeof config.enabled !== "boolean" ||
      typeof config.customInstructions !== "string" || config.customInstructions.length > 2000 ||
      !Array.isArray(config.providerPreference) || config.providerPreference.length < 1 ||
      config.providerPreference.length > 4) {
    throw new Error("Agent configuration is invalid.");
  }
  return requestJson(session, "/v1/admin/agents/" + agentId + "/config", {
    method:"PUT", body:JSON.stringify(config)
  });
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
  if (request.artifactId !== undefined && !/^[0-9a-f-]{36}$/i.test(request.artifactId)) {
    throw new Error("Attached artifact identifier is invalid.");
  }
  return requestJson<AgentGatewayResult>(
    session,
    "/v1/agents/" + encodeURIComponent(agentId) + "/run",
    {
      method: "POST",
      signal,
      body: JSON.stringify({
        taskId: request.taskId,
        ...(request.artifactId ? {artifactId:request.artifactId} : {}),
        messages: request.messages,
        maxOutputTokens: request.maxOutputTokens ?? 1024,
        temperature: request.temperature ?? 0.4
      })
    },
    120000
  );
}


export interface UaaProjectTemplate {
  id: "python-cli" | "web-static" | "android-kotlin";
  name: string;
  description: string;
  fileCount: number;
}
export interface UaaProject {
  projectId: string;
  name: string;
  templateId: UaaProjectTemplate["id"];
  templateName?: string;
  fileCount?: number;
  createdAt: string;
  updatedAt: string;
}
export async function listUaaProjectTemplates(session: AgentGatewaySession): Promise<{templates:UaaProjectTemplate[]}> {
  return requestJson<{templates:UaaProjectTemplate[]}>(session, "/v1/projects/templates", {method:"GET"});
}
export async function listUaaProjects(session: AgentGatewaySession, limit=50): Promise<{projects:UaaProject[]}> {
  if (!Number.isInteger(limit) || limit<1 || limit>100) throw new Error("Project list limit is invalid.");
  return requestJson<{projects:UaaProject[]}>(session, "/v1/projects?limit="+String(limit), {method:"GET"});
}
export async function createUaaProject(
  session: AgentGatewaySession, name: string, templateId: UaaProjectTemplate["id"]
): Promise<UaaProject> {
  if (typeof name!=="string" || !/^[A-Za-z0-9][A-Za-z0-9 _.-]{0,59}$/.test(name.trim()) ||
      !["python-cli","web-static","android-kotlin"].includes(templateId)) {
    throw new Error("Project name or starter template is invalid.");
  }
  return requestJson<UaaProject>(session, "/v1/projects", {
    method:"POST", body:JSON.stringify({name:name.trim(),templateId})
  });
}
export interface UaaProjectFile {
  path: string;
  sizeBytes: number;
}
export interface UaaProjectFileContent extends UaaProjectFile {
  projectId: string;
  content: string;
}
export async function listUaaProjectFiles(
  session: AgentGatewaySession, projectId: string
): Promise<{projectId:string;files:UaaProjectFile[]}> {
  if (!/^[0-9a-f]{32}$/.test(projectId)) throw new Error("Project identifier is invalid.");
  return requestJson<{projectId:string;files:UaaProjectFile[]}>(session, "/v1/projects/"+projectId+"/files", {method:"GET"});
}
export async function readUaaProjectFile(
  session: AgentGatewaySession, projectId: string, filePath: string
): Promise<UaaProjectFileContent> {
  if (!/^[0-9a-f]{32}$/.test(projectId) || typeof filePath!=="string" ||
      !filePath || filePath.length>512 || filePath.startsWith("/") ||
      filePath.split("/").some(part=>!part || part==="." || part===".." || !/^[A-Za-z0-9_.-]{1,100}$/.test(part))) {
    throw new Error("Project file path is invalid.");
  }
  const encoded=filePath.split("/").map(encodeURIComponent).join("/");
  return requestJson<UaaProjectFileContent>(session, "/v1/projects/"+projectId+"/files/"+encoded, {method:"GET"});
}
export interface UaaProjectEditProposal {
  proposalId: string;
  projectId?: string;
  path: string;
  baseSha256: string;
  proposedSha256: string;
  preview?: string;
  status: "pending"|"approved"|"rejected"|"stale"|"expired";
  createdAt?: string;
  expiresAt: string;
}
export async function createUaaAgentProjectEditProposal(
  session: AgentGatewaySession, projectId: string,
  input: {agentId:"atlas"|"forge"|"sentinel";path:string;goal:string}
): Promise<{proposal:UaaProjectEditProposal;summary:string;requiresOwnerApproval:true}> {
  if (!/^[0-9a-f]{32}$/.test(projectId) || !input || !["atlas","forge","sentinel"].includes(input.agentId) ||
      typeof input.path!=="string" || !input.path || input.path.length>240 || input.path.startsWith("/") ||
      input.path.split("/").some(part=>!part||part==="."||part===".."||!/^[A-Za-z0-9_.-]{1,100}$/.test(part)) ||
      typeof input.goal!=="string" || !input.goal.trim() || input.goal.length>2000) throw new Error("Agent project proposal request is invalid.");
  return requestJson(session,"/v1/projects/"+projectId+"/proposals/agent",{method:"POST",body:JSON.stringify(input)},180000);
}

export async function createUaaProjectEditProposal(
  session: AgentGatewaySession, projectId: string, path: string, content: string
): Promise<UaaProjectEditProposal> {
  if (!/^[0-9a-f]{32}$/.test(projectId) || typeof path!=="string" || !path ||
      path.length>240 || path.startsWith("/") ||
      path.split("/").some(part=>!part||part==="."||part===".."||!/^[A-Za-z0-9_.-]{1,100}$/.test(part)) ||
      typeof content!=="string" || content.length>64000) {
    throw new Error("Project edit proposal is invalid or too large.");
  }
  return requestJson<UaaProjectEditProposal>(session,"/v1/projects/"+projectId+"/proposals",{
    method:"POST",body:JSON.stringify({path,content})
  });
}
export interface UaaProjectProposalEvent {
  proposalId:string; event:"created"|"approved"|"rejected"|"stale"|"expired"; path:string;
  baseSha256:string; proposedSha256:string; createdAt:string;
}
export async function listUaaProjectProposalEvents(
  session:AgentGatewaySession, projectId:string
):Promise<{events:UaaProjectProposalEvent[]}> {
  if(!/^[0-9a-f]{32}$/.test(projectId)) throw new Error("Project identifier is invalid.");
  return requestJson<{events:UaaProjectProposalEvent[]}>(session,"/v1/projects/"+projectId+"/proposal-events?limit=50",{method:"GET"});
}

export async function listUaaProjectEditProposals(
  session: AgentGatewaySession, projectId: string
): Promise<{proposals:UaaProjectEditProposal[]}> {
  if (!/^[0-9a-f]{32}$/.test(projectId)) throw new Error("Project identifier is invalid.");
  return requestJson<{proposals:UaaProjectEditProposal[]}>(session,"/v1/projects/"+projectId+"/proposals",{method:"GET"});
}
export async function getUaaProjectEditProposal(
  session: AgentGatewaySession, projectId: string, proposalId: string
): Promise<UaaProjectEditProposal> {
  if (!/^[0-9a-f]{32}$/.test(projectId)||!/^[0-9a-f]{32}$/.test(proposalId)) throw new Error("Proposal identifier is invalid.");
  return requestJson<UaaProjectEditProposal>(session,"/v1/projects/"+projectId+"/proposals/"+proposalId,{method:"GET"});
}
export async function decideUaaProjectEditProposal(
  session: AgentGatewaySession, projectId: string, proposalId: string, approve: boolean
): Promise<{proposalId:string;status:"approved"|"rejected";sha256?:string}> {
  if (!/^[0-9a-f]{32}$/.test(projectId)||!/^[0-9a-f]{32}$/.test(proposalId)) throw new Error("Proposal identifier is invalid.");
  return requestJson<{proposalId:string;status:"approved"|"rejected";sha256?:string}>(
    session,"/v1/projects/"+projectId+"/proposals/"+proposalId+(approve?"/approve":"/reject"),{method:"POST"}
  );
}
export async function getUaaProject(session: AgentGatewaySession, projectId: string): Promise<UaaProject> {
  if (!/^[0-9a-f]{32}$/.test(projectId)) throw new Error("Project identifier is invalid.");
  return requestJson<UaaProject>(session, "/v1/projects/"+projectId, {method:"GET"});
}
export async function deleteUaaProject(session: AgentGatewaySession, projectId: string): Promise<{deleted:boolean}> {
  if (!/^[0-9a-f]{32}$/.test(projectId)) throw new Error("Project identifier is invalid.");
  return requestJson<{deleted:boolean}>(session, "/v1/projects/"+projectId, {method:"DELETE"});
}
