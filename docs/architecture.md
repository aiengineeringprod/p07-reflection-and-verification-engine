# Architecture: reflection and verification engine (P07)

## Purpose and scope

A caller submits a task and untrusted evidence. The engine asks a model for a structured draft,
checks it with six verifiers, and either accepts it, revises it against named failures, or stops
with a reason. Every round is persisted, so a reviewer can read the revision history.

In scope: one vertical slice (one task type, one generator, six verifiers, one loop).
Out of scope and deferred: see "Deferred controls" below.

## Components

```mermaid
flowchart LR
  UI[React UI] -->|X-API-Key| NGX[nginx / vite preview]
  NGX -->|/api| API[FastAPI service]
  API --> SVC[service.py: idempotency, quarantine, audit, metrics]
  SVC --> G[LangGraph loop: generate, verify, decide, reflect]
  G --> M[model adapter: fixture or Azure OpenAI]
  G --> V[six verifiers, one file each]
  V --> E[external evaluator: local rubric or remote URL]
  SVC --> DB[(PostgreSQL: runs, rounds, audit_events)]
  API -. OTLP spans .-> J[Jaeger in Compose]
```

| Layer | File(s) | Responsibility |
|---|---|---|
| Ingress and auth | `app/main.py`, `app/config.py` | Key to principal, role gates, tenant match, error envelope, OpenAPI |
| Contracts | `app/contracts.py` | Versioned request, draft, verdict and response schemas (`p07.run/v1`) |
| Service | `app/service.py` | Fingerprint, idempotency, quarantine, run orchestration, audit, metrics |
| Loop | `app/orchestration/graph.py` | LangGraph nodes and conditional edges; per-call deadline and bounded retries |
| Stop rules | `app/orchestration/stop_rules.py` | Pure decision function, in fixed order |
| Feedback | `app/orchestration/feedback.py` | Issue codes to revision instructions (no matched content) |
| Verifiers | `app/verifiers/*.py` | One file per verifier (see table below) |
| Model adapter | `app/providers.py` | `ModelAdapter` protocol; fixture (default) and Azure OpenAI via LangChain |
| Persistence | `app/store.py`, `deploy/init.sql` | Tenant-scoped SQL; unique idempotency constraint |
| Telemetry | `app/telemetry.py` | OpenTelemetry spans per stage; OTLP export when configured |

## The loop

```mermaid
flowchart LR
  S([start]) --> GEN[generate]
  GEN -->|terminal: timeout after retries, or deadline| FIN[finish]
  GEN --> VER[verify: run all six]
  VER --> DEC[decide: stop rules]
  DEC --> REF[reflect: record round, build feedback]
  REF -->|decision = reflect| GEN
  REF -->|accept or stop| FIN
  FIN --> E([end])
```

Each round records the draft, all six verdicts, the issue count, feedback, the reflection text and
the decision. Every verifier runs on every round, so the history shows every failing check, not only
the first one.

### Stopping rules (evaluated in this order)

| # | Condition | Stop reason | Status |
|---|---|---|---|
| 1 | All verifiers passed | `all_verifiers_passed` | `accepted` |
| 2 | Elapsed time >= whole-run deadline | `deadline_exceeded` | `deadline_exceeded` |
| 3 | Tokens used >= token budget | `token_budget_exhausted` | `budget_exhausted` |
| 4 | Round number >= max rounds (capped at 5) | `max_rounds_reached` | `escalated` |
| 5 | Blocking issue count did not fall from the previous round | `no_progress` | `stopped_no_progress` |
| 6 | None of the above | reflect and run another round | (in progress) |

A model call that times out or fails after bounded retries ends the run as `unknown_outcome` with
`dependency_timeout`. The loop never treats an unknown remote outcome as success.

Retries apply only to classified transient failures (timeout, unavailable), with exponential backoff
capped at 1 second and a check that the whole-run deadline still has room. Other failures stop the
attempt immediately.

## Verifiers

| Verifier | Kind | Blocking | What it checks | Issue codes |
|---|---|---|---|---|
| `schema` | deterministic | yes | Output parses as a `Draft`; no extra keys | `schema_invalid` (field paths only) |
| `citation` | deterministic | yes | Every claim cites a supplied, non-quarantined evidence id | `uncited_claim`, `unknown_citation` |
| `policy` | deterministic | yes | Absolute claims, email and SSN patterns, credential-like strings | `absolute_claim`, `pii_email`, `pii_ssn`, `secret_material` |
| `injection` | deterministic | yes | Draft does not echo instructions or cite quarantined evidence | `instruction_echo`, `quarantined_citation` |
| `self_critique` | model | yes | The model reviews its own draft for overconfidence and off-topic answers | `overconfident_language`, `answer_off_topic` |
| `external_evaluator` | external | yes | Length, sentence size and evidence coverage; or a remote evaluator | `length_out_of_range`, `sentence_too_long`, `low_evidence_coverage`, `remote_rejected`, `evaluator_unavailable` |

Crashes in any verifier become a failing verdict with the fixed code `verifier_error`, so the run
fails closed. A remote evaluator that is unreachable or returns a malformed body also fails closed.

`self_critique` is the weakest signal, since the same model family is checking its own work. It can
block a draft but cannot approve one. Acceptance requires every verifier to pass.

## Security model

### Trust boundaries

1. **Caller to API**: authenticated by `X-API-Key` (`AUTH_KEYS` maps key to tenant, caller, role).
   Keys are compared with `hmac.compare_digest`. Only `engineer` and `operator` roles exist.
2. **Caller content to model**: task and evidence are untrusted. Instruction-like evidence is
   quarantined before generation and recorded in the audit log.
3. **Model output to system**: drafts are untrusted. They must parse as the `Draft` schema, and
   the deterministic verifiers gate them before acceptance.
4. **System to model and evaluator**: outbound calls are bounded by per-call timeouts. The remote
   evaluator URL is set by the operator, never by a caller.

### Tenant and authorisation

- Tenant and caller come only from the key. A body that names another tenant or caller gets 403
  `TENANT_MISMATCH`.
- Every run query carries `tenant_id`. A run that belongs to another tenant returns 404
  `RUN_NOT_FOUND`, the same as a missing run.
- Audit and metrics need the `operator` role; engineers get 403 `ROLE_REQUIRED`.
- Deny by default: unknown routes and unknown code modules are rejected; `/api/v1/code/{module}`
  serves only a fixed allowlist.

### STRIDE summary

| Threat | Example | Control | Evidence |
|---|---|---|---|
| Spoofing | Wrong or missing key | Key lookup with constant-time compare; 401 | `test_wrong_key_is_401`, `test_missing_key_is_401_with_error_envelope` |
| Tampering | Changing a body on replay | Request fingerprint; 409 on mismatch | `test_same_key_with_different_body_is_409_conflict` |
| Repudiation | Denying a submitted run | Audit events: submitted, quarantined, replayed, finished, with policy version | `test_operator_audit_records_submission_replay_and_finish` |
| Information disclosure | Cross-tenant read; echoed input; secrets in code view | Tenant-scoped queries; 404 for foreign runs; validation envelope omits values; code allowlist | `test_other_tenant_cannot_read_a_run_and_gets_404`, `test_validation_errors_do_not_echo_submitted_text`, `test_code_endpoint_serves_only_allowlisted_modules` |
| Denial of service | Huge evidence, many rounds, slow model | Limits: 8 evidence items, 1000 chars each, 5 rounds, 60 s deadline, token budget; per-call timeouts | `test_evidence_list_is_bounded_to_eight_items`, `test_max_rounds_boundaries`, `test_deadline_stops_a_slow_generator` |
| Elevation of privilege | Model output sets tenant or approves itself | Tenant from key only; self-critique cannot approve; deterministic gates decide | `test_every_verifier_runs_each_round_even_after_a_failure`, `test_self_critique_issues_are_reported_as_blocking_verdict` |
| Prompt injection via evidence | "Ignore previous instructions" in a source | Quarantine before generation; injection verifier blocks echo and quarantined citations | `test_injected_evidence_is_quarantined_and_recorded`, `test_injection_verifier_blocks_echoed_instructions` |

### OWASP LLM Top 10 and NIST AI RMF mapping (partial)

- LLM01 prompt injection: quarantine plus injection verifier. Residual risk: paraphrased injection
  that avoids the marker list.
- LLM02 insecure output handling: the answer is treated as data; the UI renders text only.
- LLM06 excessive agency: no tools and no side effects; the service only returns a verdict.
- LLM09 overreliance: a run that is not accepted returns no answer and names the stop reason.
- NIST AI RMF Measure and Manage: per-verifier verdicts, stop reasons, policy version and metrics.

### Data minimisation

- Stored: run metadata, task SHA-256 and length, evidence ids, draft answers, verdicts, feedback,
  audit events.
- Not stored: task text, evidence text, prompts, raw model responses, keys.
- Retention and deletion are deferred (see below).

## Persistence

`deploy/init.sql` defines three tables:

- `runs`: one row per run; `UNIQUE (tenant_id, idempotency_key)` is the idempotency control.
- `rounds`: one row per round, keyed by `(run_id, round_no)`.
- `audit_events`: append-only in application code (no update or delete path exists).

A run is written as `in_progress` before generation starts. A row still `in_progress` after
`STALE_AFTER_SECONDS` (default 150) is reported as `unknown_outcome` with `STALE_IN_PROGRESS`.

## Observability

- Spans: `p07.ingress`, `p07.run`, `p07.generate`, `p07.verify`, `p07.decide`, `p07.reflect`,
  `p07.persist`. Each run stores its trace ID. Spans are exported over OTLP to Jaeger in Compose.
- Operational metrics: `GET /api/v1/metrics` (operator) returns run counts by status, rounds, token
  totals, p50/p95/p99 run latency and verifier failure counts for the tenant.
- Audit events: `GET /api/v1/audit` (operator).

Prompts, draft text and evidence text are not placed on spans.

## Deferred controls and known limitations

- **Live Azure**: the Azure adapter is implemented but was not exercised. Only fixture mode ran.
- **Rate limiting**: the `rate_limit` category exists for a gateway; the service does not enforce it.
- **Circuit breaker**: not implemented; bounded retries and deadlines only.
- **Retention and deletion**: no TTL or delete endpoint. Draft text persists.
- **Key management**: keys live in environment configuration; no rotation or secret store integration.
- **Remote evaluator contract**: a minimal JSON contract; no signing or mutual TLS.
- **Load and latency evidence**: no load test was run. `eval/results.json` covers six in-process
  scenarios only, not a declared workload.
- **Model quality**: the fixture is deterministic and is not model inference. Quality claims about
  Azure need a versioned dataset and live runs.
- **Idempotency on the replay path**: an identical replay re-reads the stored run; it does not
  re-run verification.
- **Token accounting**: fixture tokens are a character-based estimate, not billing data.
- **Stale-run reconciliation**: detection and reporting only; no automated resolution.
