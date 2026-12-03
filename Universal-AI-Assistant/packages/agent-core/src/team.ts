export type TeamName = "personal-assistant" | "coding";
export type AgentId = "mira" | "scout" | "echo" | "verity" | "atlas" | "pixel" | "forge" | "sentinel" | "skeptic";
export interface AgentDefinition {
  id: AgentId; name: string; team: TeamName; title: string; mission: string;
  capabilities: string[]; isAdmin?: boolean;
}
export const AGENTS: readonly AgentDefinition[] = [
  { id:"mira",name:"Mira",team:"personal-assistant",title:"Personal Assistant",mission:"Understand goals, converse naturally, plan tasks and explain clearly.",capabilities:["conversation","planning","task-routing"] },
  { id:"scout",name:"Scout",team:"personal-assistant",title:"Research & Discovery",mission:"Find information and gather web or YouTube sources through configured tools.",capabilities:["web-research","youtube-search","source-discovery"] },
  { id:"echo",name:"Echo",team:"personal-assistant",title:"Communication & Knowledge",mission:"Summarize, translate, draft and organize information.",capabilities:["summarization","translation","writing"] },
  { id:"verity",name:"Verity",team:"personal-assistant",title:"Fact Checker",mission:"Verify claims against evidence and report uncertainty or conflicts.",capabilities:["fact-checking","source-review","claim-analysis"] },
  { id:"atlas",name:"Atlas",team:"coding",title:"Admin & Lead Engineer",mission:"Coordinate engineering, delegate work, track projects and consolidate decisions.",capabilities:["orchestration","project-management","engineering"],isAdmin:true },
  { id:"pixel",name:"Pixel",team:"coding",title:"UI/UX Engineer",mission:"Design usable interfaces, interaction flows, mobile layouts and accessibility.",capabilities:["ui-design","ux-review","accessibility"] },
  { id:"forge",name:"Forge",team:"coding",title:"Implementation Engineer",mission:"Create project structures, implement features and integrate APIs.",capabilities:["implementation","api-integration","scaffolding"] },
  { id:"sentinel",name:"Sentinel",team:"coding",title:"QA & Security Engineer",mission:"Review privacy, security, reliability, error handling and tests.",capabilities:["testing","security-review","reliability"] },
  { id:"skeptic",name:"Skeptic",team:"coding",title:"Independent Reviewer",mission:"Challenge assumptions, inspect edge cases and suggest reasoned alternatives.",capabilities:["code-review","risk-analysis","critical-review"] }
] as const;
export function getAgent(id: AgentId): AgentDefinition | undefined { return AGENTS.find(agent => agent.id === id); }
