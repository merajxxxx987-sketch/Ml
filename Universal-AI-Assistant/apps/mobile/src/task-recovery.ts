export type RecoverableRemoteStatus =
  | "queued" | "running" | "cancel_requested" | "completed"
  | "failed" | "cancelled" | "interrupted";

export interface RecoverableRemoteRun {
  runId: string;
  goal: string;
  status: RecoverableRemoteStatus;
}
export interface RecoverableLocalTask { id: string; remoteRunId?: string; }
export interface RecoverableReport { completed: number; total: number; reviewStatus: string; }
export type RecoveredTaskStatus = "running" | "completed" | "failed" | "cancelled";

export function findRemoteRunForTask<T extends RecoverableRemoteRun>(
  task: RecoverableLocalTask, runs: readonly T[]
): T | undefined {
  if (task.remoteRunId) {
    const exact = runs.find(run => run.runId === task.remoteRunId);
    if (exact) return exact;
  }
  const marker = "Task ID: " + task.id;
  return runs.find(run => run.goal.split(/\r?\n/).some(line => line.trim() === marker));
}

export function resolveRecoveredTaskStatus(
  remoteStatus: RecoverableRemoteStatus, report?: RecoverableReport | null
): RecoveredTaskStatus {
  if (remoteStatus === "completed") {
    // A transient report-fetch failure is not proof that the completed run failed.
    // Keep it recoverable so the next refresh can validate the durable report.
    if (!report) return "running";
    const validCounts = Number.isSafeInteger(report.completed) &&
      Number.isSafeInteger(report.total) && report.completed >= 0 &&
      report.total > 0 && report.completed <= report.total;
    return validCounts && report.completed === report.total &&
      report.reviewStatus === "passed" ? "completed" : "failed";
  }
  if (remoteStatus === "failed" || remoteStatus === "interrupted") return "failed";
  if (remoteStatus === "cancelled") return "cancelled";
  return "running";
}
