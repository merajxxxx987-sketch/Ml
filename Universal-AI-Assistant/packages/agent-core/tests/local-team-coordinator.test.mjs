import test from "node:test";
import assert from "node:assert/strict";
import { buildLocalTeamPlan, buildLocalStageInput } from "../src/local-team-coordinator.ts";

test("local team run has Atlas, specialist, Sentinel, Atlas sequence", () => {
  assert.deepEqual(buildLocalTeamPlan("forge").map(x => x.agentId), ["atlas", "forge", "sentinel", "atlas"]);
});
test("Atlas cannot delegate to itself as the specialist", () => {
  assert.equal(buildLocalTeamPlan("atlas")[1].agentId, "forge");
});
test("task and previous notes are bounded and clearly marked", () => {
  const input = buildLocalStageInput("x".repeat(4000), "review", "y".repeat(5000));
  assert.ok(input.length < 7000);
  assert.ok(input.includes("untrusted working notes"));
  assert.ok(input.includes("x".repeat(3000)));
});
