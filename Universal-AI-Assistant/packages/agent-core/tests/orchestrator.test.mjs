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
