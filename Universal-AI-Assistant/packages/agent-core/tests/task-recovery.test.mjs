import test from "node:test";
import assert from "node:assert/strict";
import { findRemoteRunForTask, resolveRecoveredTaskStatus } from "../../../apps/mobile/src/task-recovery.ts";

const run = (runId, goal, status) => ({runId,goal,status});

test("recovery prefers persisted remote run ID over a legacy task marker", () => {
  const byId = run("a".repeat(32),"Unrelated run","failed");
  const legacy = run("b".repeat(32),"Execute queued task\nTask ID: local-1","completed");
  assert.equal(findRemoteRunForTask({id:"local-1",remoteRunId:"a".repeat(32)},[legacy,byId]),byId);
});

test("legacy recovery matches the exact Task ID line, not a substring", () => {
  const partial = run("a".repeat(32),"Task ID: local-10","completed");
  const exact = run("b".repeat(32),"Execute task\n Task ID: local-1 \nOwner approval required","running");
  assert.equal(findRemoteRunForTask({id:"local-1"},[partial,exact]),exact);
  assert.equal(findRemoteRunForTask({id:"local-2"},[partial]),undefined);
});

test("a completed remote run is successful only with full completion and passed review", () => {
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:3,total:3,reviewStatus:"passed"}),"completed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:2,total:3,reviewStatus:"passed"}),"failed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:3,total:3,reviewStatus:"pending"}),"failed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:0,total:0,reviewStatus:"passed"}),"failed");
});

test("missing completed-run report stays recoverable instead of being falsely failed", () => {
  assert.equal(resolveRecoveredTaskStatus("completed",null),"running");
  assert.equal(resolveRecoveredTaskStatus("completed",undefined),"running");
});

test("invalid completion counters cannot create a false successful task", () => {
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:-1,total:3,reviewStatus:"passed"}),"failed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:4,total:3,reviewStatus:"passed"}),"failed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:3.5,total:3,reviewStatus:"passed"}),"failed");
  assert.equal(resolveRecoveredTaskStatus("completed",{completed:Number.NaN,total:3,reviewStatus:"passed"}),"failed");
});

test("recovery maps active and terminal remote states without inventing success", () => {
  for (const status of ["queued","running","cancel_requested"]) {
    assert.equal(resolveRecoveredTaskStatus(status), "running");
  }
  assert.equal(resolveRecoveredTaskStatus("failed"),"failed");
  assert.equal(resolveRecoveredTaskStatus("interrupted"),"failed");
  assert.equal(resolveRecoveredTaskStatus("cancelled"),"cancelled");
});
