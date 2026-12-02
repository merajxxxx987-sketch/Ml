import test from "node:test";
import assert from "node:assert/strict";
import { AGENTS } from "../src/team.ts";
import {
  buildAgentSystemPrompt,
  getAgentAllowedOperations,
  getAgentPlaybook,
  validateAgentPlaybooks
} from "../src/agent-playbooks.ts";

test("every registered agent has a named playbook with responsibilities and boundaries", () => {
  assert.deepEqual(validateAgentPlaybooks(), []);
  assert.equal(AGENTS.length, 9);
  for (const agent of AGENTS) {
    const playbook = getAgentPlaybook(agent.id);
    assert.ok(playbook);
    assert.equal(playbook.displayName, agent.name);
    assert.ok(playbook.objective.length > 20);
    assert.ok(playbook.responsibilities.length > 0);
    assert.ok(playbook.boundaries.length > 0);
  }
});

test("agent prompts include role, global safety rules and truthful reporting", () => {
  for (const agent of AGENTS) {
    const prompt = buildAgentSystemPrompt(agent.id);
    assert.ok(prompt.includes(agent.name));
    assert.ok(prompt.includes("NON-NEGOTIABLE BOUNDARIES"));
    assert.ok(prompt.includes("do not simulate its result"));
    assert.ok(prompt.includes("owner approval"));
    assert.ok(prompt.includes("RECOMMENDED TOOL CATALOG"));
    assert.ok(prompt.includes("This client-side prompt cannot execute tools"));
    assert.ok(prompt.includes("signed owner session"));
    assert.ok(prompt.includes("scanner-approved artifact"));
    assert.ok(prompt.includes("configured private worker"));
  }
});

test("only engineering and review specialists receive typed worker operations", () => {
  assert.deepEqual(getAgentAllowedOperations("mira"), []);
  assert.deepEqual(getAgentAllowedOperations("scout"), []);
  assert.deepEqual(getAgentAllowedOperations("echo"), []);
  assert.deepEqual(getAgentAllowedOperations("verity"), []);
  assert.ok(getAgentAllowedOperations("atlas").includes("apk.inspect"));
  assert.ok(getAgentAllowedOperations("pixel").includes("apk.decode_resources"));
  assert.ok(getAgentAllowedOperations("forge").includes("source.semgrep"));
  assert.ok(getAgentAllowedOperations("sentinel").includes("secrets.gitleaks"));
  assert.ok(getAgentAllowedOperations("skeptic").includes("filesystem.trivy"));
});

test("agent tool instructions do not imply that catalogued tools or web connectors are live", () => {
  assert.ok(getAgentPlaybook("scout").boundaries.some(x => x.includes("not currently wired")));
  assert.ok(getAgentPlaybook("atlas").boundaries.some(x => x.includes("Admin/")));
  assert.ok(getAgentPlaybook("forge").boundaries.some(x => x.includes("live integration")));
});
