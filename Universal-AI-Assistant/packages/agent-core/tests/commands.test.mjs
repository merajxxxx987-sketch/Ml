import test from "node:test";
import assert from "node:assert/strict";
import { parseAdminCommand } from "../src/commands.ts";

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
