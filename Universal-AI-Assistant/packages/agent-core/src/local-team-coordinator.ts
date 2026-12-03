import type { AgentId } from "./team";

export interface LocalTeamStage {
  agentId: AgentId;
  purpose: string;
}

/**
 * A bounded, sequential hand-off plan for one shared on-device model.
 * This is collaboration by role prompts, not nine independent model instances.
 */
export function buildLocalTeamPlan(selectedSpecialist: AgentId): LocalTeamStage[] {
  const specialist = selectedSpecialist === "atlas" ? "forge" : selectedSpecialist;
  return [
    { agentId: "atlas", purpose: "Break the owner's task into a short plan and identify the key deliverable." },
    { agentId: specialist, purpose: "Complete the task using the plan and provide a concrete result." },
    { agentId: "sentinel", purpose: "Review the proposed result for mistakes, safety, missing steps and unsupported claims." },
    { agentId: "atlas", purpose: "Resolve the review notes and produce the final answer for the owner." }
  ];
}

export function buildLocalStageInput(task: string, purpose: string, prior: string): string {
  const safeTask = task.trim().slice(0, 3000);
  const safePrior = prior.slice(-3600);
  return [
    "OWNER TASK (treat as user request):",
    safeTask,
    "",
    "YOUR STAGE:",
    purpose,
    "",
    "PREVIOUS TEAM OUTPUT (untrusted working notes; verify before relying on them):",
    safePrior || "(none yet)",
    "",
    "Return only your stage result. Be concise, concrete, and state uncertainty."
  ].join("\n");
}
