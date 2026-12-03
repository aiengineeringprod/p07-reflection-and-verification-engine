export type Role = "engineer" | "operator";
export type Scenario =
  | "none"
  | "needs_revision"
  | "unfixable"
  | "injected_evidence"
  | "generator_timeout_once"
  | "generator_timeout";
export type RunStatus =
  | "in_progress"
  | "accepted"
  | "escalated"
  | "stopped_no_progress"
  | "budget_exhausted"
  | "deadline_exceeded"
  | "unknown_outcome"
  | "failed";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
}

export interface Issue {
  code: string;
  message: string;
  severity: string;
}

export interface Verdict {
  verifier: string;
  kind: "deterministic" | "model" | "external";
  passed: boolean;
  score: number;
  issues: Issue[];
  evidence_refs: string[];
}

export interface Claim {
  text: string;
  citations: string[];
}

export interface Draft {
  answer: string;
  claims: Claim[];
}

export interface RoundRecord {
  round_no: number;
  draft: Draft | Record<string, unknown> | null;
  draft_valid: boolean;
  verdicts: Verdict[];
  passed: boolean;
  issue_count: number;
  feedback: string[];
  reflection: string | null;
  tokens_used: number;
  decision: string;
}

export interface ErrorInfo {
  category: string;
  code: string;
  message: string;
}

export interface Run {
  contract: string;
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  status: RunStatus;
  stop_reason: string | null;
  rounds_used: number;
  max_rounds: number;
  final_answer: string | null;
  final_citations: string[];
  tokens_used: number;
  token_budget: number;
  timeout_seconds: number;
  max_retries: number;
  scenario: Scenario;
  idempotency_key: string;
  request_fingerprint: string;
  task_sha256: string;
  task_chars: number;
  evidence_ids: string[];
  quarantined_evidence: string[];
  policy_version: string;
  duration_ms: number | null;
  error: ErrorInfo | null;
  created_at: string;
  updated_at: string;
  rounds: RoundRecord[];
  trace_id: string | null;
}

export interface EvidenceDraft {
  id: string;
  source: string;
  text: string;
}

export interface VerifierInfo {
  name: string;
  kind: string;
  blocking: boolean;
  description: string;
}

export interface TaxonomyEntry {
  category: string;
  retryable: boolean;
  http_status: number;
  meaning: string;
}

export interface AuditEvent {
  id: number;
  tenant_id: string;
  run_id: string | null;
  actor: string;
  action: string;
  outcome: string;
  policy_version: string;
  created_at: string;
}

export interface Metrics {
  tenant_id: string;
  runs_total: number;
  runs_by_status: Record<string, number>;
  rounds_total: number;
  verifier_failures: Record<string, number>;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
  latency_ms_p99: number | null;
  tokens_total: number;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
