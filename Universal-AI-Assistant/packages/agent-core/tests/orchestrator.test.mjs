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
 assert.ok(validatePlan(many).some(x=>x.includes("8 tasks")));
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

test("skeptic cannot be assigned to a task when independent review is required",()=>{
 const p=plan([{...task("review"),assignedTo:"skeptic"}]);
 assert.ok(validatePlan(p).some(item=>item.includes("Skeptic must remain unassigned")));
 let called=0;
 return executePlan(p,{run:async()=>{called++;return {};}}).then(report=>{
  assert.equal(report.accepted,false);
  assert.equal(called,0);
 });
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


test("plan validation rejects invalid task states and duplicate dependencies",()=>{
 const invalid=plan([task("root"),task("child",["root","root"])]);
 invalid.tasks[1].status="mystery";
 const errors=validatePlan(invalid);
 assert.ok(errors.some(item=>item.includes("invalid status")));
 assert.ok(errors.some(item=>item.includes("duplicate dependencies")));
});

test("agent handoffs are bounded before dependent agents receive them",async()=>{
 const p=plan([task("research"),{...task("implement",["research"]),assignedTo:"forge"}]);
 let handoff;
 const report=await executePlan(p,{run:async(t,_signal,context)=>{
  if(t.id==="research") return {
   taskId:t.id,agentId:t.assignedTo,summary:"s".repeat(1000),details:"d".repeat(4000),
   evidence:Array.from({length:10},(_,i)=>({label:"e".repeat(120),url:"https://example.test/"+"x".repeat(2027),note:"n".repeat(500)})),
   warnings:Array.from({length:10},()=>"w".repeat(500)),completedAt:"now"
  };
  handoff=context.dependencyResults[0];
  return {taskId:t.id,agentId:t.assignedTo,summary:"implemented",completedAt:"now"};
 }});
 assert.equal(report.executions.every(item=>item.status==="completed"),true);
 assert.equal(handoff.summary.length,1000);
 assert.equal(handoff.details.length,4000);
 assert.equal(handoff.evidence.length,10);
 assert.equal(handoff.evidence[0].label.length,120);
 assert.equal(handoff.evidence[0].url.length,2048);
 assert.equal(handoff.evidence[0].note.length,500);
 assert.equal(handoff.warnings.length,10);
 assert.equal(handoff.warnings[0].length,500);
});

test("malformed and oversized agent results fail closed",async()=>{
 const cases=[
  {summary:""},
  {summary:"x".repeat(1001)},
  {summary:"ok",details:"x".repeat(4001)},
  {summary:"ok",evidence:[{label:"x".repeat(121)}]},
  {summary:"ok",warnings:Array.from({length:11},()=>"warning")}
 ];
 for(const partial of cases){
  const report=await executePlan(plan([task("one")]),{
   run:async t=>({taskId:t.id,agentId:t.assignedTo,completedAt:"now",...partial})
  });
  assert.equal(report.executions[0].status,"failed");
 }
});

test("malformed independent reviewer findings are rejected",async()=>{
 const report=await executePlan(plan([task("one")]),{
  run:async t=>({taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"}),
  review:async()=>({reviewerId:"skeptic",approved:true,summary:"Looks good.",findings:["x".repeat(501)]})
 });
 assert.equal(report.reviewStatus,"failed");
});

test("independent review is skipped when execution is cancelled",async()=>{
 const controller=new AbortController();
 let reviewed=false;
 const report=await executePlan(plan([task("one")]),{
  run:async t=>{controller.abort();return {taskId:t.id,agentId:t.assignedTo,summary:"done",completedAt:"now"};},
  review:async()=>{reviewed=true;return {reviewerId:"skeptic",approved:true,summary:"reviewed"};}
 },controller.signal);
 assert.equal(reviewed,false);
 assert.equal(report.reviewStatus,"pending");
 assert.ok(report.errors.some(item=>item.includes("cancelled")));
});


test("agent plan limits match the authenticated gateway contract",()=>{
 const eight=plan(Array.from({length:8},(_,i)=>task("t"+i)));
 assert.deepEqual(validatePlan(eight),[]);
 const nine=plan(Array.from({length:9},(_,i)=>task("t"+i)));
 assert.ok(validatePlan(nine).some(item=>item.includes("8 tasks")));
 const longDescription=plan([task("long")]);
 longDescription.tasks[0].description="x".repeat(4001);
 assert.ok(validatePlan(longDescription).some(item=>item.includes("1–4000 characters")));
 const tooManyDependencies=plan([task("root"),task("child",Array.from({length:9},(_,i)=>"d"+i))]);
 assert.ok(validatePlan(tooManyDependencies).some(item=>item.includes("invalid dependencies")));
 const unsafeId=plan([task("../escape")]);
 assert.ok(validatePlan(unsafeId).some(item=>item.includes("safe characters")));
});
