import test from "node:test";
import assert from "node:assert/strict";
import { resolveExecutionBackend } from "../src/execution-mode.ts";

const ready = {
  mode: "local_first",
  localRuntimeAvailable: true,
  cloudConsentEnabled: false,
  cloudProviderConfigured: false,
  cloudReachable: false
};

test("local-first chooses on-device execution without cloud credentials", () => {
  assert.deepEqual(resolveExecutionBackend(ready), {
    backend: "local", reason: "local_available", mayRetryOnCloud: false
  });
});

test("local-first never sends data to cloud without explicit owner consent", () => {
  assert.equal(resolveExecutionBackend({
    ...ready, localRuntimeAvailable: false, cloudProviderConfigured: true,
    cloudReachable: true
  }).backend, "unavailable");
});

test("local-first may use cloud only after consent, configuration and reachability", () => {
  assert.deepEqual(resolveExecutionBackend({
    ...ready, localRuntimeAvailable: false, cloudConsentEnabled: true,
    cloudProviderConfigured: true, cloudReachable: true
  }), {
    backend: "cloud", reason: "cloud_explicitly_enabled", mayRetryOnCloud: false
  });
});

test("local-only never falls back to cloud, even when cloud is ready", () => {
  assert.deepEqual(resolveExecutionBackend({
    ...ready, mode: "local_only", localRuntimeAvailable: false,
    cloudConsentEnabled: true, cloudProviderConfigured: true, cloudReachable: true
  }), {
    backend: "unavailable", reason: "local_runtime_unavailable", mayRetryOnCloud: false
  });
});

test("cloud-first still requires explicit consent and falls back locally", () => {
  assert.equal(resolveExecutionBackend({
    ...ready, mode: "cloud_first", cloudProviderConfigured: true, cloudReachable: true
  }).backend, "local");
  assert.equal(resolveExecutionBackend({
    ...ready, mode: "cloud_first", localRuntimeAvailable: false,
    cloudConsentEnabled: true, cloudProviderConfigured: true, cloudReachable: true
  }).backend, "cloud");
});

test("cloud-first reports unavailable when neither route is safe and ready", () => {
  assert.equal(resolveExecutionBackend({
    ...ready, mode: "cloud_first", localRuntimeAvailable: false
  }).backend, "unavailable");
});
