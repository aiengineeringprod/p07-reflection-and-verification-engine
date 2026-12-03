import type { EvidenceDraft, Run, RoundRecord, RunStatus, Verdict } from "./types";

export type Phase = "generate" | "verify" | "reflect";

export interface PlaybackStep {
  round: number;
  phase: Phase;
  record: RoundRecord | null;
}

export const MAX_EVIDENCE = 8;
const ID_PATTERN = /^[a-z0-9][a-z0-9_-]{0,31}$/;

/** Turns recorded rounds into the generate -> verify -> reflect sequence shown by the animation. */
export function buildPlayback(rounds: RoundRecord[]): PlaybackStep[] {
  return rounds.flatMap((record) => [
    { round: record.round_no, phase: "generate" as const, record: null },
    { round: record.round_no, phase: "verify" as const, record },
    { round: record.round_no, phase: "reflect" as const, record },
  ]);
}

/** Client-side mirror of the server's evidence rules. The server remains the authority. */
export function validateEvidence(items: EvidenceDraft[]): string[] {
  const problems: string[] = [];
  if (items.length === 0) problems.push("Add at least one evidence item.");
  if (items.length > MAX_EVIDENCE) problems.push(`Use at most ${MAX_EVIDENCE} evidence items.`);
  const seen = new Set<string>();
  for (const item of items) {
    if (!ID_PATTERN.test(item.id)) problems.push(`Evidence id "${item.id}" must be lowercase letters, digits, - or _.`);
    if (seen.has(item.id)) problems.push(`Evidence id "${item.id}" is used more than once.`);
    seen.add(item.id);
    if (!item.text.trim()) problems.push(`Evidence "${item.id}" needs text.`);
    if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(item.text)) problems.push(`Evidence "${item.id}" contains control characters.`);
  }
  return problems;
}

export function verdictSummary(verdicts: Verdict[]): { passed: number; total: number; failing: string[] } {
  const failing = verdicts.filter((verdict) => !verdict.passed).map((verdict) => verdict.verifier);
  return { passed: verdicts.length - failing.length, total: verdicts.length, failing };
}

export const STOP_LABELS: Record<string, string> = {
  all_verifiers_passed: "All verifiers passed",
  max_rounds_reached: "Round limit reached: escalate to a person",
  no_progress: "No progress: blocking issues did not fall",
  token_budget_exhausted: "Token budget spent",
  deadline_exceeded: "Whole-run deadline reached",
  generator_unavailable: "Model call failed after bounded retries",
};

export function stopLabel(stop: string | null): string {
  if (!stop) return "Still running";
  return STOP_LABELS[stop] ?? stop.replace(/_/g, " ");
}

export const STATUS_LABELS: Record<RunStatus, string> = {
  in_progress: "In progress",
  accepted: "Accepted",
  escalated: "Escalated",
  stopped_no_progress: "Stopped: no progress",
  budget_exhausted: "Budget exhausted",
  deadline_exceeded: "Deadline exceeded",
  unknown_outcome: "Unknown outcome",
  failed: "Failed",
};

export function statusTone(status: RunStatus): "good" | "warn" | "bad" | "neutral" {
  if (status === "accepted") return "good";
  if (status === "escalated" || status === "stopped_no_progress" || status === "budget_exhausted") return "warn";
  if (status === "unknown_outcome" || status === "failed" || status === "deadline_exceeded") return "bad";
  return "neutral";
}

export function outcomeSentence(run: Run): string {
  if (run.status === "accepted") {
    return `Accepted after ${run.rounds_used} round(s). Every verifier passed on the final draft.`;
  }
  if (run.status === "unknown_outcome") {
    return "The outcome is unknown. A model call did not return. Nothing was accepted; reconcile before retrying.";
  }
  if (run.status === "in_progress") return "This run has not finished.";
  return `Not accepted: ${stopLabel(run.stop_reason)}. Escalate to a reviewer with the revision history.`;
}

export function formatTokens(run: Run): string {
  return `${run.tokens_used} of ${run.token_budget} tokens`;
}

export function budgetPercent(run: Run): number {
  if (run.token_budget <= 0) return 0;
  return Math.min(100, Math.round((run.tokens_used / run.token_budget) * 100));
}

export function fitsRequest(evidence: EvidenceDraft[], task: string, purpose: string): boolean {
  return task.trim().length >= 5 && purpose.trim().length >= 5 && validateEvidence(evidence).length === 0;
}

export interface GradeableQuestion {
  correct: number;
}

/** Scores a quiz track. Unanswered questions and wrong answers earn no credit. */
export function gradeQuiz(questions: GradeableQuestion[], answers: Record<number, number>): { score: number; total: number } {
  const score = questions.filter((question, index) => answers[index] === question.correct).length;
  return { score, total: questions.length };
}
