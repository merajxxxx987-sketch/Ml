import test from "node:test";
import assert from "node:assert/strict";
import { validateToolRequest, TOOL_CAPABILITIES } from "../src/tool-execution.ts";

const base = {
  requestId: "req-1", operation: "apk.inspect", artifactId: "artifact-1",
  expectedSha256: "a".repeat(64), workspaceId: "workspace-1",
  requestedBy: "sentinel", risk: "read-only", approval: "not-required"
};

test("tool capability catalog only contains broker allowlisted typed operations", () => {
  assert.deepEqual(TOOL_CAPABILITIES.map(x => x.operation), [
    "apk.inspect", "apk.decompile", "apk.decode_resources",
    "source.semgrep", "secrets.gitleaks", "filesystem.trivy"
  ]);
});

test("permits authorized read-only agent request with immutable digest", () => {
  assert.deepEqual(validateToolRequest(base), { allowed: true });
});

test("rejects arbitrary operations and malformed digests", () => {
  assert.equal(validateToolRequest({ ...base, operation: "shell.exec" }).allowed, false);
  assert.equal(validateToolRequest({ ...base, expectedSha256: "../etc/passwd" }).allowed, false);
});

test("rejects agents outside operation capability", () => {
  assert.equal(validateToolRequest({ ...base, requestedBy: "mira" }).allowed, false);
});

test("rejects malformed runtime fields without throwing", () => {
  assert.equal(validateToolRequest({ ...base, requestId: 42 }).allowed, false);
  assert.equal(validateToolRequest({ ...base, expectedSha256: null }).allowed, false);
  assert.equal(validateToolRequest({ ...base, approval: "owner-is-admin" }).allowed, false);
  assert.equal(validateToolRequest(null).allowed, false);
});

test("rejects attempts to elevate a read-only operation into a write operation", () => {
  const request = { ...base, operation: "apk.decode_resources", risk: "source-write", approval: "granted" };
  assert.equal(validateToolRequest(request).allowed, false);
});
