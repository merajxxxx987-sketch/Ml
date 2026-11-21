import type { AgentId } from "./team";
export type TaskStatus = "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled";
export interface AgentTask { id:string; title:string; description:string; assignedTo:AgentId; status:TaskStatus; dependsOn?:string[]; }
export interface AgentResult { taskId:string; agentId:AgentId; summary:string; details?:string; evidence?:Array<{label:string;url?:string;note?:string}>; warnings?:string[]; completedAt:string; }
/** A real model/tool runner is injected by the server; this package never fakes AI execution. */
export interface AgentRunner { run(task:AgentTask,signal?:AbortSignal):Promise<AgentResult>; }
export interface OrchestrationPlan { goal:string; tasks:AgentTask[]; requireIndependentReview:boolean; }
export function validatePlan(plan:OrchestrationPlan):string[] {
 const errors:string[]=[]; const ids=new Set<string>();
 for(const task of plan.tasks){if(!task.id.trim())errors.push("Every task needs an id.");if(ids.has(task.id))errors.push("Duplicate task id: "+task.id);ids.add(task.id);if(!task.title.trim())errors.push("Task "+task.id+" needs a title.");if(!task.description.trim())errors.push("Task "+task.id+" needs a description.");}
 for(const task of plan.tasks)for(const dep of task.dependsOn??[]){if(!ids.has(dep))errors.push("Task "+task.id+" depends on unknown task "+dep+".");if(dep===task.id)errors.push("Task "+task.id+" cannot depend on itself.");}
 return errors;
}
