import test from "node:test";
import assert from "node:assert/strict";
import { validateProviderTask, getFallbackProviders } from "../src/provider-contract.ts";

const valid = {
  taskId: "task-123",
  agentId: "mira",
  providerPreference: ["gemini", "groq"],
  model: "fast-model-v1",
  messages: [{ role: "user", content: "Explain this code simply." }],
  maxOutputTokens: 1024,
  temperature: 0.4
};

test("accepts a bounded mobile-safe provider task", () => {
  assert.deepEqual(validateProviderTask(valid), { allowed: true });
});

test("rejects malformed provider, model, agent and message values", () => {
  assert.equal(validateProviderTask({ ...valid, providerPreference: ["unknown"] }).allowed, false);
  assert.equal(validateProviderTask({ ...valid, model: "../../shell" }).allowed, false);
  assert.equal(validateProviderTask({ ...valid, agentId: "root" }).allowed, false);
  assert.equal(validateProviderTask({ ...valid, messages: [{ role: "tool", content: "run" }] }).allowed, false);
  assert.equal(validateProviderTask(null).allowed, false);
});

test("rejects duplicate providers and oversized context/output", () => {
  assert.equal(validateProviderTask({ ...valid, providerPreference: ["gemini", "gemini"] }).allowed, false);
  assert.equal(validateProviderTask({ ...valid, maxOutputTokens: 99999 }).allowed, false);
  assert.equal(validateProviderTask({ ...valid, messages: [{ role: "user", content: "x".repeat(12001) }] }).allowed, false);
});

test("only transient failures permit configured provider fallback", () => {
  assert.deepEqual(getFallbackProviders("gemini", ["gemini", "groq", "qwen"], "rate_limit"), ["groq", "qwen"]);
  assert.deepEqual(getFallbackProviders("gemini", ["groq"], "timeout"), ["groq"]);
  assert.deepEqual(getFallbackProviders("gemini", ["groq"], "authentication"), []);
  assert.deepEqual(getFallbackProviders("gemini", ["groq"], "policy"), []);
});
