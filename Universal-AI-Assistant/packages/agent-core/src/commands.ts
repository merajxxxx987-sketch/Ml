import type { AgentId } from "./team";

export const ADMIN_COMMANDS = {
  auto: "Handle the request end-to-end.",
  assistant: "Use the personal assistant team.",
  chat: "Natural conversation using relevant saved context.",
  search: "Search the web and return useful source links.",
  web: "Research the web and compare evidence.",
  youtube: "Find relevant YouTube videos and channels.",
  music: "Find songs and legitimate music catalog links.",
  ask: "Answer directly. Do not edit repository files.",
  explain: "Explain step by step. Do not edit files.",
  research: "Investigate using available sources. Do not edit files.",
  plan: "Create a practical plan and acceptance criteria. Do not edit files.",
  brainstorm: "Generate ideas and compare trade-offs. Do not edit files.",
  compare: "Compare options against explicit criteria. Do not edit files.",
  doctor: "Diagnose project structure and likely root causes. Do not edit files.",
  audit: "Read-only security, privacy and reliability audit.",
  security: "Read-only security and privacy audit.",
  perf: "Inspect performance hotspots.",
  accessibility: "Audit accessibility and usability.",
  database: "Review schema, migrations and data consistency.",
  migrate: "Plan a safe migration with rollback.",
  docs: "Create or update project documentation.",
  automate: "Build repeatable automation with safe triggers.",
  build: "Implement the requested feature with tests.",
  fix: "Find the root cause and make the smallest safe fix.",
  debug: "Trace failures from evidence.",
  optimize: "Inspect and optimize measurable bottlenecks.",
  ui: "Focus on UI quality and platform conventions.",
  api: "Focus on API contracts, validation and rate limits.",
  test: "Create or improve tests.",
  refactor: "Improve structure while preserving behavior.",
  release: "Prepare a release review only; never publish without approval.",
  recover: "Safely inspect and recover existing project work."
} as const;

export type AdminCommand = keyof typeof ADMIN_COMMANDS;
export type TaskStatus = "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled";

export interface ParsedCommand {
  mode: AdminCommand;
  task: string;
  adminPrefixUsed: boolean;
  priority: "normal" | "urgent";
  assignedTo: AgentId;
  requiresApproval: boolean;
}

const READ_ONLY = new Set<AdminCommand>([
  "ask", "explain", "research", "plan", "brainstorm", "compare",
  "doctor", "audit", "security", "release"
]);

/** Admin/ raises priority and routes to Atlas; it is never an authentication token. */
export function parseAdminCommand(raw: string): ParsedCommand {
  const input = raw.trim();
  const match = input.match(/^admin\s*\/\s*(.*)$/is);
  if (!match) return {
    mode: "auto", task: input, adminPrefixUsed: false,
    priority: "normal", assignedTo: "mira", requiresApproval: false
  };

  const body = (match[1] ?? "").trim();
  if (!body) return {
    mode: "auto", task: "", adminPrefixUsed: true,
    priority: "urgent", assignedTo: "atlas", requiresApproval: false
  };

  const [candidate, ...rest] = body.split(/\s+/);
  const key = candidate.toLowerCase().replace(/:$/, "") as AdminCommand;
  const known = Object.prototype.hasOwnProperty.call(ADMIN_COMMANDS, key);
  const mode: AdminCommand = known ? key : "auto";
  return {
    mode,
    task: known ? rest.join(" ").trim() : body,
    adminPrefixUsed: true,
    priority: "urgent",
    assignedTo: "atlas",
    requiresApproval: !READ_ONLY.has(mode)
  };
}


export interface AdminPriorityTask {
  id: string;
  title: string;
  description: string;
  assignedTo: AgentId;
  dependsOn?: string[];
}

/**
 * Admin/ requests deliberately traverse every specialist before the independent
 * Skeptic review. This is priority routing, not permission to perform gated actions.
 */
export function buildAdminPriorityPlan(taskId: string, taskTitle: string, requiresApproval: boolean): AdminPriorityTask[] {
  if (!/^[A-Za-z0-9_.:-]{1,128}$/.test(taskId) || !taskTitle.trim() || taskTitle.length > 200) {
    throw new Error("Admin priority task identity or title is invalid.");
  }
  const approval = requiresApproval
    ? "Implementation or external changes require separate explicit owner approval; do not perform them without it."
    : "This is a read-only task; do not modify files or perform external actions.";
  const stages: Array<{ id: string; title: string; assignedTo: AgentId; description: string }> = [
    { id: "atlas", title: "Atlas coordinates the Admin task", assignedTo: "atlas", description: "Coordinate the highest-priority owner task, define acceptance criteria, sequence all specialist reviews, and identify approval boundaries." },
    { id: "mira", title: "Mira clarifies scope and user intent", assignedTo: "mira", description: "Check the request scope, constraints, expected outcome and any ambiguity. Preserve the owner's stated requirements." },
    { id: "scout", title: "Scout gathers relevant evidence", assignedTo: "scout", description: "Gather relevant facts and available evidence. Clearly distinguish verified findings from assumptions and unavailable external checks." },
    { id: "echo", title: "Echo organizes the findings", assignedTo: "echo", description: "Organize specialist findings into a coherent, actionable handoff without inventing missing facts or completed actions." },
    { id: "verity", title: "Verity checks factual accuracy", assignedTo: "verity", description: "Cross-check claims, identify contradictions and unsupported assumptions, and state remaining uncertainty." },
    { id: "pixel", title: "Pixel checks user experience impact", assignedTo: "pixel", description: "Review interface, accessibility, mobile usability and user-facing consequences where relevant; state when a UI change is not applicable." },
    { id: "forge", title: "Forge prepares implementation or action", assignedTo: "forge", description: "Identify concrete code changes or safe actions that can actually be performed with available capabilities. Never claim an unavailable tool ran. " + approval },
    { id: "sentinel", title: "Sentinel performs security and quality review", assignedTo: "sentinel", description: "Review privacy, security, reliability, test coverage, rollback and approval requirements. Block unsafe or unsupported completion claims." }
  ];
  return stages.map((stage, index) => ({
    id: "admin-" + taskId.slice(0, 80) + "-" + stage.id,
    title: stage.title,
    description: stage.description + " Owner task: " + taskTitle,
    assignedTo: stage.assignedTo,
    ...(index > 0 ? { dependsOn: ["admin-" + taskId.slice(0, 80) + "-" + stages[index - 1].id] } : {})
  }));
}
