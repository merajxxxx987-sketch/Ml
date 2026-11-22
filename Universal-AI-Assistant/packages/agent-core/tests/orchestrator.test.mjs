import test from "node:test";
import assert from "node:assert/strict";
import { executePlan, topologicalOrder, validatePlan } from "../src/orchestrator.ts";

const task=(id,dependsOn=[])=>({id,title:id,description:"Do "+id,assignedTo:"atlas",status:"queued",dependsOn});
const plan=(tasks)=>({goal:"Ship a safe feature",tasks,requireIndependentReview:true});

test("dependency order is respected",()=>{
 const p=plan([task("c",["b"]),task("a"),task("b",["a"])]);
 assert.deepEqual(topologicalOrder(p).map(x=>x.id),["a","b","c"]);
});

test("cycles and missing dependencies are rejected before execution",async()=>{
 const p=plan([task("a",["b"]),task("b",["a"])]);
 assert.ok(validatePlan(p).some(x=>x.includes("cycle")));
 let called=0;
 const report=await executePlan(p,{run:async()=>{called++;throw Error("must not run");}});
 assert.equal(report.accepted,false); assert.equal(called,0);
});

test("failed prerequisite blocks dependent but unrelated task continues",async()=>{
 const p=plan([task("root"),task("child",["root"]),task("other")]);
 const report=await executePlan(p,{run:async t=>{if(t.id==="root")throw Error("provider unavailable");return {taskId:t.id,agentId:t.assignedTo,summary:"ok",completedAt:"now"};}});
 assert.equal(report.executions.find(x=>x.taskId==="root").status,"failed");
 assert.equal(report.executions.find(x=>x.taskId==="child").status,"blocked");
 assert.equal(report.executions.find(x=>x.taskId==="other").status,"completed");
});

test("dependent agents receive bounded handoffs from their completed prerequisite agents",async()=>{
 const p=plan([task("research"),{...task("verify",["research"]),assignedTo:"verity"}]);
 let received;
 const report=await executePlan(p,{run:async(t,_signal,context)=>{
  if(t.id==="verify") received=context.dependencyResults;
  return {taskId:t.id,agentId:t.assignedTo,summary:"Result from "+t.id,details:"Evidence from "+t.id,completedAt:"now"};
 }});
 assert.equal(report.executions.every(item=>item.status==="completed"),true);
 assert.equal(received.length,1);
 assert.equal(received[0].taskId,"research");
 assert.equal(received[0].agentId,"atlas");
});

test("mismatched runner result is rejected",async()=>{
 const report=await executePlan(plan([task("one")]),{run:async()=>({taskId:"other",agentId:"atlas",summary:"fake",completedAt:"now"})});
 assert.equal(report.executions[0].status,"failed");
});

test("malformed runtime input is rejected without throwing",()=>{
 assert.ok(validatePlan({goal:"",tasks:[null],requireIndependentReview:false}).length>0);
 assert.ok(validatePlan({goal:"x",tasks:"not-an-array",requireIndependentReview:false}).length>0);
});

test("unknown agent assignments and oversized plans are rejected",()=>{
 const unknown=plan([task("bad")]); unknown.tasks[0].assignedTo="admin";
 assert.ok(validatePlan(unknown).some(x=>x.includes("unknown agent")));
 const many=plan(Array.from({length:101},(_,i)=>task("t"+i)));
 assert.ok(validatePlan(many).some(x=>x.includes("100 tasks")));
});

test("required independent review stays pending until a separate reviewer is configured",async()=>{
 const p=plan([task("one")]);
 const pending=await executePlan(p,{run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"})});
 assert.equal(pending.reviewStatus,"pending");
 const passed=await executePlan(p,{
  run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"}),
  review:async()=>({reviewerId:"skeptic",approved:true,summary:"Independent review passed."})
 });
 assert.equal(passed.reviewStatus,"passed");
});

test("reviewer cannot be the same agent that executed the task",async()=>{
 const p=plan([task("one")]);
 const report=await executePlan(p,{
  run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"}),
  review:async()=>({reviewerId:"atlas",approved:true,summary:"Not independent."})
 });
 assert.equal(report.reviewStatus,"failed");
});

test("review can request changes without falsifying task execution",async()=>{
 const p=plan([task("one")]);
 const report=await executePlan(p,{
  run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"}),
  review:async()=>({reviewerId:"skeptic",approved:false,summary:"Needs another pass.",findings:["Missing edge case"]})
 });
 assert.equal(report.reviewStatus,"changes-requested");
});

test("execution refuses to run without an injected task runner",async()=>{
 const report=await executePlan(plan([task("one")]),null);
 assert.equal(report.accepted,false);
 assert.equal(report.reviewStatus,"failed");
});

test("plans that do not require peer review report that state explicitly",async()=>{
 const p=plan([task("one")]); p.requireIndependentReview=false;
 const report=await executePlan(p,{run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"})});
 assert.equal(report.reviewStatus,"not-required");
});
