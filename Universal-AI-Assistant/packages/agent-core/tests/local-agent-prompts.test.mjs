import test from "node:test";
import assert from "node:assert/strict";
import { AGENTS } from "../src/team.ts";
import { buildLocalAgentSystemPrompt } from "../src/local-agent-prompts.ts";

test("all nine specialists have a constrained local role prompt", () => {
  assert.equal(AGENTS.length, 9);
  for (const agent of AGENTS) {
    const prompt = buildLocalAgentSystemPrompt(agent.id, "approved note");
    assert.ok(prompt.includes("SPECIALIST ID: " + agent.id));
    assert.ok(prompt.includes("ROLE: " + agent.title));
    assert.ok(prompt.includes("approved note"));
    assert.ok(prompt.includes("no tools, network, file access"));
  }
});
test("Atlas is admin lead without permission bypass", () => {
  const prompt = buildLocalAgentSystemPrompt("atlas");
  assert.ok(prompt.includes("ADMIN LEAD"));
  assert.ok(prompt.includes("never bypass owner approval"));
});
test("unknown specialist is rejected", () => {
  assert.throws(() => buildLocalAgentSystemPrompt("unknown"), /Unknown local agent/);
});
test("approved knowledge is bounded", () => {
  const prompt = buildLocalAgentSystemPrompt("mira", "x".repeat(7000));
  assert.ok(prompt.length < 8000);
});
