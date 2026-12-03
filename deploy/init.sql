-- P07 schema. Applied once by the Postgres container and by the test fixture.
-- Data minimisation: the task text and evidence text are never stored, only hashes and ids.
-- Draft answers are stored because the revision history is the product's evidence.

CREATE TABLE IF NOT EXISTS runs (
  id UUID PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  caller_id TEXT NOT NULL,
  purpose TEXT NOT NULL,
  status TEXT NOT NULL,
  stop_reason TEXT,
  idempotency_key TEXT NOT NULL,
  request_fingerprint TEXT NOT NULL,
  task_sha256 TEXT NOT NULL,
  task_chars INTEGER NOT NULL,
  evidence_ids JSONB NOT NULL DEFAULT '[]',
  quarantined_evidence JSONB NOT NULL DEFAULT '[]',
  max_rounds INTEGER NOT NULL,
  rounds_used INTEGER NOT NULL DEFAULT 0,
  token_budget INTEGER NOT NULL,
  tokens_used INTEGER NOT NULL DEFAULT 0,
  timeout_seconds DOUBLE PRECISION NOT NULL,
  max_retries INTEGER NOT NULL,
  scenario TEXT NOT NULL,
  final_answer TEXT,
  final_citations JSONB NOT NULL DEFAULT '[]',
  error_category TEXT,
  error_code TEXT,
  error_message TEXT,
  duration_ms DOUBLE PRECISION,
  trace_id TEXT,
  policy_version TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT runs_idempotency UNIQUE (tenant_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS runs_tenant_created ON runs (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS rounds (
  run_id UUID NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  round_no INTEGER NOT NULL,
  draft JSONB,
  draft_valid BOOLEAN NOT NULL,
  verdicts JSONB NOT NULL,
  passed BOOLEAN NOT NULL,
  issue_count INTEGER NOT NULL,
  feedback JSONB NOT NULL DEFAULT '[]',
  reflection TEXT,
  tokens_used INTEGER NOT NULL,
  decision TEXT NOT NULL,
  PRIMARY KEY (run_id, round_no)
);

CREATE TABLE IF NOT EXISTS audit_events (
  id BIGSERIAL PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  run_id UUID,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  outcome TEXT NOT NULL,
  policy_version TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_tenant_created ON audit_events (tenant_id, created_at DESC);
