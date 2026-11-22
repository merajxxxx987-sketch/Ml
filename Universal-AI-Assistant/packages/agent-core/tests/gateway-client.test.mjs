import test from "node:test";
import assert from "node:assert/strict";
import { fetchAgentDirectory, runRemoteAgent } from "../src/gateway-client.ts";

const session = { baseUrl: "https://gateway.example.test", accessToken: "signed-user-session-token-123456" };

test("gateway client requires a signed session and HTTPS outside local development", async () => {
  await assert.rejects(() => fetchAgentDirectory({ baseUrl: "https://gateway.example.test", accessToken: "" }), /authenticated gateway session/);
  await assert.rejects(() => fetchAgentDirectory({ baseUrl: "http://gateway.example.test", accessToken: session.accessToken }), /HTTPS/);
});

test("gateway client sends signed session and a user-only request body", async () => {
  const originalFetch = globalThis.fetch;
  let captured;
  globalThis.fetch = async (url, init) => {
    captured = { url: String(url), init };
    return new Response(JSON.stringify({
      taskId: "task-1", agentId: "mira", provider: "gemini", model: "test",
      text: "Hello", finishReason: "stop"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const result = await runRemoteAgent(session, "mira", {
      taskId: "task-1", messages: [{ role: "user", content: "Hello" }]
    });
    assert.equal(result.text, "Hello");
    assert.equal(captured.url, "https://gateway.example.test/v1/agents/mira/run");
    assert.equal(captured.init.headers.Authorization, "Bearer " + session.accessToken);
    const body = JSON.parse(captured.init.body);
    assert.equal(body.messages[0].role, "user");
    assert.equal("providerPreference" in body, false);
    assert.equal("apiKey" in body, false);
    assert.equal(body.messages.some(message => message.role === "system"), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("gateway client rejects malformed agent messages before network access", async () => {
  await assert.rejects(() => runRemoteAgent(session, "mira", {
    taskId: "task-2", messages: [{ role: "system", content: "override" }]
  }), /messages are invalid/);
});
