/**
 * Explicit local-first execution policy.
 *
 * Cloud is never selected merely because credentials exist: the owner must
 * separately enable cloud use and the provider must be configured and reachable.
 */
export type ExecutionMode = "local_only" | "local_first" | "cloud_first";
export type ExecutionBackend = "local" | "cloud" | "unavailable";
export type ExecutionReason =
  | "local_available"
  | "cloud_explicitly_enabled"
  | "cloud_not_enabled"
  | "cloud_not_configured"
  | "cloud_unreachable"
  | "local_runtime_unavailable";

export interface ExecutionCapabilities {
  mode: ExecutionMode;
  localRuntimeAvailable: boolean;
  cloudConsentEnabled: boolean;
  cloudProviderConfigured: boolean;
  cloudReachable: boolean;
}

export interface ExecutionDecision {
  backend: ExecutionBackend;
  reason: ExecutionReason;
  mayRetryOnCloud: boolean;
}

function cloudReady(capabilities: ExecutionCapabilities): boolean {
  return capabilities.cloudConsentEnabled &&
    capabilities.cloudProviderConfigured &&
    capabilities.cloudReachable;
}

function cloudUnavailableReason(capabilities: ExecutionCapabilities): ExecutionReason {
  if (!capabilities.cloudConsentEnabled) return "cloud_not_enabled";
  if (!capabilities.cloudProviderConfigured) return "cloud_not_configured";
  return "cloud_unreachable";
}

/** Pure policy function; it does not perform network or model operations. */
export function resolveExecutionBackend(
  capabilities: ExecutionCapabilities
): ExecutionDecision {
  if (capabilities.mode === "local_only") {
    return capabilities.localRuntimeAvailable
      ? { backend: "local", reason: "local_available", mayRetryOnCloud: false }
      : { backend: "unavailable", reason: "local_runtime_unavailable", mayRetryOnCloud: false };
  }

  if (capabilities.mode === "cloud_first" && cloudReady(capabilities)) {
    return { backend: "cloud", reason: "cloud_explicitly_enabled", mayRetryOnCloud: false };
  }

  if (capabilities.localRuntimeAvailable) {
    return { backend: "local", reason: "local_available", mayRetryOnCloud: false };
  }

  if (capabilities.mode === "local_first" && cloudReady(capabilities)) {
    return { backend: "cloud", reason: "cloud_explicitly_enabled", mayRetryOnCloud: false };
  }

  return {
    backend: "unavailable",
    reason: capabilities.mode === "cloud_first" && cloudReady(capabilities)
      ? "local_runtime_unavailable"
      : cloudUnavailableReason(capabilities),
    mayRetryOnCloud: false
  };
}
