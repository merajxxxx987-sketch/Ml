import test from "node:test";
import assert from "node:assert/strict";
import { ADMIN_COMMANDS, buildAdminPriorityPlan, parseAdminCommand } from "../src/commands.ts";

test("normal requests stay normal and route to Mira", () => {
  const parsed = parseAdminCommand("Explain Python");
  assert.equal(parsed.priority, "normal");
  assert.equal(parsed.assignedTo, "mira");
  assert.equal(parsed.adminPrefixUsed, false);
});

test("Admin/ routes urgent work to Atlas", () => {
  const parsed = parseAdminCommand("Admin/ Please inspect my app");
  assert.equal(parsed.priority, "urgent");
  assert.equal(parsed.assignedTo, "atlas");
  assert.equal(parsed.task, "Please inspect my app");
});

test("named commands are case-insensitive", () => {
  const parsed = parseAdminCommand("admin/BUILD Add offline mode");
  assert.equal(parsed.mode, "build");
  assert.equal(parsed.task, "Add offline mode");
  assert.equal(parsed.requiresApproval, true);
});

test("read-only commands do not require implementation approval", () => {
  assert.equal(parseAdminCommand("Admin/security Review config").requiresApproval, false);
  assert.equal(parseAdminCommand("Admin/ask What is Kotlin?").requiresApproval, false);
});

test("Admin/ alone never grants permissions", () => {
  const parsed = parseAdminCommand("Admin/");
  assert.equal(parsed.task, "");
  assert.equal(parsed.assignedTo, "atlas");
  assert.equal(parsed.priority, "urgent");
  assert.equal(parsed.requiresApproval, false);
});

test("the full legacy command registry remains available", () => {
  const expected = ["auto","assistant","chat","search","web","youtube","music","ask","explain","research","plan","brainstorm","compare","doctor","audit","security","perf","accessibility","database","migrate","docs","automate","build","fix","debug","optimize","ui","api","test","refactor","release","recover"];
  assert.deepEqual(Object.keys(ADMIN_COMMANDS).sort(), expected.sort());
});

test("recovery and release retain their distinct approval behavior", () => {
  assert.equal(parseAdminCommand("Admin/recover restore project files").requiresApproval, true);
  assert.equal(parseAdminCommand("Admin/release review readiness").requiresApproval, false);
});


test("Admin priority plan coordinates all eight specialists in dependency order", () => {
  const plan = buildAdminPriorityPlan("task-123", "Finish the UAA integration", true);
  assert.deepEqual(plan.map(item => item.assignedTo),
    ["atlas", "mira", "scout", "echo", "verity", "pixel", "forge", "sentinel"]);
  assert.equal(plan.length, 8);
  assert.deepEqual(plan[0].dependsOn, undefined);
  for (let index = 1; index < plan.length; index++) {
    assert.deepEqual(plan[index].dependsOn, [plan[index - 1].id]);
  }
  assert.ok(plan.every(item => item.description.includes("Finish the UAA integration")));
  assert.match(plan[6].description, /explicit owner approval/);
  assert.ok(!plan.some(item => item.assignedTo === "skeptic"));
});

test("Admin priority plan keeps read-only work read-only and rejects unsafe task IDs", () => {
  const plan = buildAdminPriorityPlan("read-only", "Audit source", false);
  assert.match(plan[6].description, /read-only task/);
  assert.throws(() => buildAdminPriorityPlan("../bad", "Audit source", false), /invalid/i);
  assert.throws(() => buildAdminPriorityPlan("ok", " ", false), /invalid/i);
});
