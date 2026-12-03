import test from "node:test";
import assert from "node:assert/strict";
import { executeRemotePlan } from "../src/gateway-runner.ts";

const session = { baseUrl: "https://gateway.example.test", accessToken: "signed-user-session-token-123456" };

function plan(assignedTo = "atlas", requireIndependentReview = true) {
  return {
    goal: "Deliver a tested change",
    requireIndependentReview,
    tasks: [{
      id: "task-1", title: "Implement change", description: "Make a safe implementation and report evidence.",
      assignedTo, status: "queued"
    }]
  };
}

test("remote plan runs assigned specialist then independent Skeptic review", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), body: JSON.parse(init.body) });
    const isReview = String(url).includes("/skeptic/run");
    const text = isReview
      ? JSON.stringify({ approved: true, summary: "Independent review passed.", findings: [] })
      : "Implementation result with evidence.";
    const agentId = isReview ? "skeptic" : "atlas";
    const taskId = isReview ? "review-task-1" : "task-1";
    return new Response(JSON.stringify({
      taskId, agentId, provider: "gemini", model: "test-model", text, finishReason: "stop"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const report = await executeRemotePlan(session, plan());
    assert.equal(report.accepted, true);
    assert.equal(report.executions[0].status, "completed");
    assert.equal(report.reviewStatus, "passed");
    assert.equal(report.review.reviewerId, "skeptic");
    assert.equal(calls.length, 2);
    assert.ok(calls[1].url.endsWith("/v1/agents/skeptic/run"));
    assert.ok(calls[1].body.messages[0].content.includes("Independent review"));
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Skeptic cannot review a plan when Skeptic was one of its assignees", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({
    taskId: "task-1", agentId: "skeptic", provider: "gemini", model: "test-model",
    text: "Review task result", finishReason: "stop"
  }), { status: 200, headers: { "Content-Type": "application/json" } });
  try {
    const report = await executeRemotePlan(session, plan("skeptic", true));
    assert.equal(report.accepted, false);
    assert.deepEqual(report.executions, []);
    assert.equal(report.reviewStatus, "failed");
    assert.match(report.errors[0], /Skeptic must remain unassigned/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("plans without independent review do not dispatch an extra reviewer", async () => {
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return new Response(JSON.stringify({
      taskId: "task-1", agentId: "atlas", provider: "gemini", model: "test-model",
      text: "Done", finishReason: "stop"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  try {
    const report = await executeRemotePlan(session, plan("atlas", false));
    assert.equal(report.reviewStatus, "not-required");
    assert.equal(calls, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("dependent remote agents receive prerequisite findings as an untrusted team handoff", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), body: JSON.parse(init.body) });
    const scout = String(url).endsWith("/v1/agents/scout/run");
    return new Response(JSON.stringify({
      taskId: scout ? "research" : "verify",
      agentId: scout ? "scout" : "verity",
      provider: "gemini",
      model: "test-model",
      text: scout ? "Found primary source A." : "Verified source A.",
      finishReason: "stop"
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  const collaborationPlan = {
    goal: "Research then independently verify",
    requireIndependentReview: false,
    tasks: [
      { id: "research", title: "Research", description: "Find sources.", assignedTo: "scout", status: "queued" },
      { id: "verify", title: "Verify", description: "Check research.", assignedTo: "verity", status: "queued", dependsOn: ["research"] }
    ]
  };
  try {
    const report = await executeRemotePlan(session, collaborationPlan);
    assert.equal(report.executions.every(item => item.status === "completed"), true);
    assert.equal(calls.length, 2);
    assert.ok(calls[1].url.endsWith("/v1/agents/verity/run"));
    const prompt = calls[1].body.messages[0].content;
    assert.ok(prompt.includes("TEAM HANDOFF"));
    assert.ok(prompt.includes("Found primary source A."));
    assert.ok(prompt.includes("UNTRUSTED DATA"));
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("gateway runner truncates provider results to the orchestrator contract", async()=>{
 const originalFetch=globalThis.fetch;
 const large="x".repeat(7000);
 globalThis.fetch=async()=>new Response(JSON.stringify({
  taskId:"task-1",agentId:"atlas",provider:"gemini",model:"test-model",text:large,finishReason:"stop"
 }),{status:200,headers:{"Content-Type":"application/json"}});
 try{
  const report=await executeRemotePlan(session,plan("atlas",false));
  assert.equal(report.executions[0].status,"completed");
  assert.equal(report.executions[0].result.summary.length,1000);
  assert.equal(report.executions[0].result.details.length,4000);
 }finally{globalThis.fetch=originalFetch;}
});

test("gateway runner bounds independent reviewer summaries and findings", async()=>{
 const originalFetch=globalThis.fetch;
 globalThis.fetch=async(url)=>{
  const isReview=String(url).includes("/skeptic/run");
  return new Response(JSON.stringify({
   taskId:isReview?"review-task-1":"task-1",
   agentId:isReview?"skeptic":"atlas",
   provider:"gemini",model:"test-model",
   text:isReview?JSON.stringify({approved:true,summary:"s".repeat(3000),findings:Array.from({length:25},()=>"f".repeat(700))}):"done",
   finishReason:"stop"
  }),{status:200,headers:{"Content-Type":"application/json"}});
 };
 try{
  const report=await executeRemotePlan(session,plan());
  assert.equal(report.reviewStatus,"passed");
  assert.equal(report.review.summary.length,2000);
  assert.equal(report.review.findings.length,20);
  assert.equal(report.review.findings[0].length,500);
 }finally{globalThis.fetch=originalFetch;}
});
