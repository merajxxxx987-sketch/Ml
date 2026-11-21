import test from "node:test";
import assert from "node:assert/strict";
import { AGENTS, getAgent } from "../src/team.ts";

test("the team contains exactly nine uniquely identified specialists", () => {
  assert.equal(AGENTS.length, 9);
  assert.equal(new Set(AGENTS.map(agent => agent.id)).size, 9);
  assert.equal(new Set(AGENTS.map(agent => agent.name)).size, 9);
});

test("Atlas is the only designated admin lead and all four assistant roles exist", () => {
  assert.equal(getAgent("atlas")?.isAdmin, true);
  assert.equal(AGENTS.filter(agent => agent.isAdmin).length, 1);
  for (const id of ["mira", "scout", "echo", "verity"]) {
    assert.equal(getAgent(id)?.team, "personal-assistant");
  }
  for (const id of ["atlas", "pixel", "forge", "sentinel", "skeptic"]) {
    assert.equal(getAgent(id)?.team, "coding");
  }
});
