import { AGENTS, type AgentId } from "./team.ts";
export type TaskStatus = "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled" | "blocked";
export interface AgentTask { id:string; title:string; description:string; assignedTo:AgentId; status:TaskStatus; dependsOn?:string[]; }
export interface AgentResult { taskId:string; agentId:AgentId; summary:string; details?:string; evidence?:Array<{label:string;url?:string;note?:string}>; warnings?:string[]; completedAt:string; }
export interface AgentReview { reviewerId:AgentId; approved:boolean; summary:string; findings?:string[]; }
export interface AgentRunContext { dependencyResults:AgentResult[]; }
export interface AgentRunner {
 run(task:AgentTask,signal?:AbortSignal,context?:AgentRunContext):Promise<AgentResult>;
 /** Optional, separately executed reviewer. Must be independent from task assignees. */
 review?(plan:OrchestrationPlan,results:AgentResult[],signal?:AbortSignal):Promise<AgentReview>;
}
export interface OrchestrationPlan { goal:string; tasks:AgentTask[]; requireIndependentReview:boolean; }
export interface TaskExecution { taskId:string; status:TaskStatus; result?:AgentResult; error?:string; }
export type ReviewStatus = "not-required" | "pending" | "passed" | "changes-requested" | "failed";
export interface ExecutionReport { accepted:boolean; executions:TaskExecution[]; errors:string[]; reviewStatus:ReviewStatus; review?:AgentReview; }

/** Validate IDs, references, sizes and dependency cycles before any agent is called. */
export function validatePlan(plan:OrchestrationPlan):string[] {
 const errors:string[]=[];
 if(!plan || typeof plan.goal!=="string" || !plan.goal.trim() || plan.goal.length>2000) errors.push("A plan needs a valid goal (1–2000 characters).");
 if(!plan || typeof plan.requireIndependentReview!=="boolean") errors.push("Review requirement must be explicit.");
 if(!plan || !Array.isArray(plan.tasks) || plan.tasks.length===0) {
  errors.push("A plan needs at least one task.");
  return errors;
 }
 if(plan.tasks.length>8) return ["A plan cannot contain more than 8 tasks; this matches the authenticated gateway limit."];
 const validAgents=new Set(AGENTS.map(agent=>agent.id));
 const ids=new Set<string>();
 for(const task of plan.tasks){
  if(!task || typeof task.id!=="string" || !/^[A-Za-z0-9_.:-]{1,128}$/.test(task.id)){errors.push("Every task needs a valid ID (1–128 safe characters).");continue;}
  if(ids.has(task.id)) errors.push("Duplicate task id: "+task.id);
  ids.add(task.id);
  if(typeof task.title!=="string" || !task.title.trim() || task.title.length>200) errors.push("Task "+task.id+" needs a valid title (1–200 characters).");
  if(typeof task.description!=="string" || !task.description.trim() || task.description.length>4000) errors.push("Task "+task.id+" needs a valid description (1–4000 characters).");
  if(!validAgents.has(task.assignedTo)) errors.push("Task "+task.id+" has an unknown agent assignment.");
  if(!["queued","running","waiting","completed","failed","cancelled","blocked"].includes(task.status)) errors.push("Task "+task.id+" has an invalid status.");
  if(task.dependsOn!==undefined && (!Array.isArray(task.dependsOn) || task.dependsOn.length>8 || task.dependsOn.some((dep:unknown)=>typeof dep!=="string" || !/^[A-Za-z0-9_.:-]{1,128}$/.test(dep)))) errors.push("Task "+task.id+" has invalid dependencies (maximum 8 safe IDs).");
  if(Array.isArray(task.dependsOn) && new Set(task.dependsOn).size!==task.dependsOn.length) errors.push("Task "+task.id+" contains duplicate dependencies.");
 }
 if(plan.requireIndependentReview && plan.tasks.some(task=>task?.assignedTo==="skeptic")) {
  errors.push("Skeptic must remain unassigned when an independent review is required.");
 }
 if(errors.length) return errors;
 for(const task of plan.tasks) for(const dep of task.dependsOn??[]){
  if(!ids.has(dep)) errors.push("Task "+task.id+" depends on unknown task "+dep+".");
  if(dep===task.id) errors.push("Task "+task.id+" cannot depend on itself.");
 }
 if(errors.length) return errors;
 const byId=new Map(plan.tasks.map(task=>[task.id,task]));
 const visiting=new Set<string>(), visited=new Set<string>();
 const visit=(id:string):void=>{
  if(visiting.has(id)){errors.push("Dependency cycle detected at task "+id+".");return;}
  if(visited.has(id)) return;
  visiting.add(id);
  for(const dep of byId.get(id)?.dependsOn??[]) visit(dep);
  visiting.delete(id); visited.add(id);
 };
 for(const task of plan.tasks) visit(task.id);
 return [...new Set(errors)];
}

/** Return dependency-first order. Invalid plans return an empty list. */
export function topologicalOrder(plan:OrchestrationPlan):AgentTask[] {
 if(validatePlan(plan).length) return [];
 const byId=new Map(plan.tasks.map(task=>[task.id,task]));
 const visited=new Set<string>(), ordered:AgentTask[]=[];
 const visit=(task:AgentTask):void=>{
  if(visited.has(task.id)) return;
  visited.add(task.id);
  for(const dep of task.dependsOn??[]) visit(byId.get(dep)!);
  ordered.push(task);
 };
 for(const task of plan.tasks) visit(task);
 return ordered;
}

/** Keep agent-to-agent context small and structured; never forward unbounded tool output. */
function boundedDependencyResult(result:AgentResult):AgentResult {
 const evidence=(Array.isArray(result.evidence)?result.evidence:[]).slice(0,10).flatMap(item=>{
  if(!item || typeof item.label!=="string") return [];
  return [{label:item.label.slice(0,120),
   ...(typeof item.url==="string"?{url:item.url.slice(0,2048)}:{}),
   ...(typeof item.note==="string"?{note:item.note.slice(0,500)}:{})}];
 });
 return {
  taskId:result.taskId,agentId:result.agentId,
  summary:result.summary.slice(0,1000),
  ...(typeof result.details==="string"?{details:result.details.slice(0,4000)}:{}),
  ...(evidence.length?{evidence}:{}),
  ...(Array.isArray(result.warnings)?{warnings:result.warnings.filter((item):item is string=>typeof item==="string").slice(0,10).map(item=>item.slice(0,500))}:{}),
  completedAt:result.completedAt.slice(0,64)
 };
}

function validateAgentResult(result:AgentResult,task:AgentTask):string|undefined {
 if(!result || typeof result!=="object" || result.taskId!==task.id || result.agentId!==task.assignedTo)
  return "Runner returned a result for the wrong task or agent.";
 if(typeof result.summary!=="string" || !result.summary.trim() || result.summary.length>1000)
  return "Runner returned an invalid summary (1–1000 characters required).";
 if(result.details!==undefined && (typeof result.details!=="string" || result.details.length>4000))
  return "Runner returned invalid or oversized details.";
 if(typeof result.completedAt!=="string" || !result.completedAt.trim() || result.completedAt.length>64)
  return "Runner returned an invalid completion timestamp.";
 if(result.evidence!==undefined && (!Array.isArray(result.evidence) || result.evidence.length>10 ||
   result.evidence.some(item=>!item || typeof item.label!=="string" || !item.label.trim() ||
    item.label.length>120 || (item.url!==undefined && (typeof item.url!=="string" || item.url.length>2048)) ||
    (item.note!==undefined && (typeof item.note!=="string" || item.note.length>500)))))
  return "Runner returned invalid or oversized evidence.";
 if(result.warnings!==undefined && (!Array.isArray(result.warnings) || result.warnings.length>10 ||
   result.warnings.some(item=>typeof item!=="string" || item.length>500)))
  return "Runner returned invalid or oversized warnings.";
 return undefined;
}

/**
 * Execute through an injected trusted runner only. No authentication, persistence,
 * provider credentials or sandbox are supplied here. Required review stays pending
 * unless a separate reviewer is explicitly injected and passes identity checks.
 */
export async function executePlan(plan:OrchestrationPlan,runner:AgentRunner,signal?:AbortSignal):Promise<ExecutionReport>{
 if(!runner || typeof runner.run!=="function") return {accepted:false,executions:[],errors:["A trusted task runner must be configured."],reviewStatus:"failed"};
 const errors=validatePlan(plan);
 if(errors.length) return {accepted:false,executions:[],errors,reviewStatus:"failed"};
 const executions:TaskExecution[]=[];
 const statusById=new Map<string,TaskStatus>();
 for(const task of topologicalOrder(plan)){
  if(signal?.aborted){statusById.set(task.id,"cancelled");executions.push({taskId:task.id,status:"cancelled",error:"Execution cancelled."});continue;}
  const blocked=(task.dependsOn??[]).find(dep=>statusById.get(dep)!=="completed");
  if(blocked){statusById.set(task.id,"blocked");executions.push({taskId:task.id,status:"blocked",error:"Prerequisite did not complete: "+blocked});continue;}
  statusById.set(task.id,"running");
  try{
   const dependencyResults=(task.dependsOn??[]).flatMap(dep=>{const completed=executions.find(item=>item.taskId===dep);return completed?.result?[boundedDependencyResult(completed.result)]:[];});
   const result=await runner.run(task,signal,{dependencyResults});
   const resultError=validateAgentResult(result,task);
   if(resultError) throw new Error(resultError);
   statusById.set(task.id,"completed"); executions.push({taskId:task.id,status:"completed",result});
  }catch(error){
   const message=error instanceof Error?error.message:"Unknown runner error";
   statusById.set(task.id,signal?.aborted?"cancelled":"failed");
   executions.push({taskId:task.id,status:signal?.aborted?"cancelled":"failed",error:message});
  }
 }
 if(!plan.requireIndependentReview) return {accepted:true,executions,errors:[],reviewStatus:"not-required"};
 if(executions.some(item=>item.status!=="completed")) return {accepted:true,executions,errors:[],reviewStatus:"pending"};
 if(!runner.review) return {accepted:true,executions,errors:[],reviewStatus:"pending"};
 if(signal?.aborted) return {accepted:true,executions,errors:["Independent review was skipped because execution was cancelled."],reviewStatus:"pending"};
 try{
  const results=executions.flatMap(item=>item.result?[item.result]:[]);
  const review=await runner.review(plan,results,signal);
  const assigned=new Set(plan.tasks.map(task=>task.assignedTo));
  const validAgents=new Set(AGENTS.map(agent=>agent.id));
  if(!review || !validAgents.has(review.reviewerId) || assigned.has(review.reviewerId) ||
    typeof review.approved!=="boolean" || typeof review.summary!=="string" ||
    !review.summary.trim() || review.summary.length>2000 ||
    (review.findings!==undefined && (!Array.isArray(review.findings) || review.findings.length>20 ||
      review.findings.some(item=>typeof item!=="string" || item.length>500))))
   return {accepted:true,executions,errors:["Independent reviewer identity or review result is invalid."],reviewStatus:"failed"};
  return {accepted:true,executions,errors:[],reviewStatus:review.approved?"passed":"changes-requested",review};
 }catch(error){
  return {accepted:true,executions,errors:[error instanceof Error?error.message:"Independent review failed."],reviewStatus:"failed"};
 }
}
