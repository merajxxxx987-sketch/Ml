import { AGENTS, type AgentId } from "./team";
export type TaskStatus = "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled" | "blocked";
export interface AgentTask { id:string; title:string; description:string; assignedTo:AgentId; status:TaskStatus; dependsOn?:string[]; }
export interface AgentResult { taskId:string; agentId:AgentId; summary:string; details?:string; evidence?:Array<{label:string;url?:string;note?:string}>; warnings?:string[]; completedAt:string; }
export interface AgentRunner { run(task:AgentTask,signal?:AbortSignal):Promise<AgentResult>; }
export interface OrchestrationPlan { goal:string; tasks:AgentTask[]; requireIndependentReview:boolean; }
export interface TaskExecution { taskId:string; status:TaskStatus; result?:AgentResult; error?:string; }
export interface ExecutionReport { accepted:boolean; executions:TaskExecution[]; errors:string[]; }

/** Validate IDs, references and dependency cycles before any agent is called. */
export function validatePlan(plan:OrchestrationPlan):string[] {
 const errors:string[]=[];
 if(!plan || typeof plan.goal!=="string" || !plan.goal.trim()) errors.push("A plan needs a goal.");
 if(!plan || !Array.isArray(plan.tasks) || plan.tasks.length===0) {
  errors.push("A plan needs at least one task.");
  return errors;
 }
 if(plan.tasks.length>100) return ["A plan cannot contain more than 100 tasks."];
 const validAgents=new Set(AGENTS.map(agent=>agent.id));
 const ids=new Set<string>();
 for(const task of plan.tasks){
  if(!task || typeof task.id!=="string" || !task.id.trim()){errors.push("Every task needs an id.");continue;}
  if(ids.has(task.id)) errors.push("Duplicate task id: "+task.id);
  ids.add(task.id);
  if(typeof task.title!=="string" || !task.title.trim()) errors.push("Task "+task.id+" needs a title.");
  if(typeof task.title!=="string" || !task.title.trim() || task.title.length>200) errors.push("Task "+task.id+" needs a valid title (1–200 characters).");
  if(typeof task.description!=="string" || !task.description.trim() || task.description.length>8000) errors.push("Task "+task.id+" needs a valid description (1–8000 characters).");
  if(!validAgents.has(task.assignedTo)) errors.push("Task "+task.id+" has an unknown agent assignment.");
  if(task.dependsOn!==undefined && (!Array.isArray(task.dependsOn) || task.dependsOn.length>20 || task.dependsOn.some((dep:unknown)=>typeof dep!=="string"))) errors.push("Task "+task.id+" has invalid dependencies (maximum 20).");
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

/**
 * Execute through an injected trusted runner only. This helper does not provide
 * authentication, persistence, provider credentials, or independent AI review.
 * A failed prerequisite blocks its dependants; unrelated tasks may continue.
 */
export async function executePlan(plan:OrchestrationPlan,runner:AgentRunner,signal?:AbortSignal):Promise<ExecutionReport>{
 const errors=validatePlan(plan);
 if(errors.length) return {accepted:false,executions:[],errors};
 const executions:TaskExecution[]=[];
 const statusById=new Map<string,TaskStatus>();
 for(const task of topologicalOrder(plan)){
  if(signal?.aborted){statusById.set(task.id,"cancelled");executions.push({taskId:task.id,status:"cancelled",error:"Execution cancelled."});continue;}
  const blocked=(task.dependsOn??[]).find(dep=>statusById.get(dep)!=="completed");
  if(blocked){statusById.set(task.id,"blocked");executions.push({taskId:task.id,status:"blocked",error:"Prerequisite did not complete: "+blocked});continue;}
  statusById.set(task.id,"running");
  try{
   const result=await runner.run(task,signal);
   if(result.taskId!==task.id || result.agentId!==task.assignedTo) throw new Error("Runner returned a result for the wrong task or agent.");
   statusById.set(task.id,"completed"); executions.push({taskId:task.id,status:"completed",result});
  }catch(error){
   const message=error instanceof Error?error.message:"Unknown runner error";
   statusById.set(task.id,signal?.aborted?"cancelled":"failed");
   executions.push({taskId:task.id,status:signal?.aborted?"cancelled":"failed",error:message});
  }
 }
 return {accepted:true,executions,errors:[]};
}
