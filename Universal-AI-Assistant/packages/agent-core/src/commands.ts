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
