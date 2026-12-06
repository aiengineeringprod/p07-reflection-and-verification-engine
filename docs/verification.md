# Verification report (P07)

## Current isolated fixture Compose release

The 2026-12-05 working-tree campaign passed **96 backend, 16 default frontend
and 3 browser tests**, with zero skipped tests. Images built successfully;
the Compose-served UI passed readiness, 10-path OpenAPI and Swagger smoke checks.
The browser verified accepted revisions, run history and metrics, learning/API
pages, seven-answer quiz grading and phone overflow. Eight current captures
are persisted in `docs/screenshots/` and linked from the README.
The separate optional DOM suite was not rerun in this campaign.

The initial container run exposed a missing `deploy/init.sql` in the test image.
The API/test build now uses the project-root context and `/app/backend` layout;
only the test stage copies the repository-relative schema.
All 23 database API cases execute and pass rather than failing for missing assets.
The screenshot harness honors the isolated output directory, and missing browser
credentials or failed heading checks now fail explicitly.

[Machine-readable report](../../../quality/ci-checks/p07-browser-release/results.json)
and redacted sibling logs record the final commands and cleanup.
Source SHA-256: `f7e6c85e86064ed0eddf4f757ebb4147e01714ecdbb9dd1f20abcf0e1bb6b826`.
Owned namespace: `ci-p07-829b8aab87fa`; cleanup passed.

Run `python3 .github/scripts/compose_ci.py --project-id p07 --browser` from the
project root. The fixture runner uses temporary example-based credentials, never
the real `.env`. Existing databases and volumes were not changed.
Live Azure, hosted Actions, clean-checkout reproduction, trace query, load/model
evaluation and independent acceptance remain unverified.

## Historical native verification

The remaining sections describe the original native run, not the current campaign.

Date of run: 2026-12-03. Environment: macOS (Darwin 27.2), Python 3.11.16 venv, Node 26.10,
native PostgreSQL 17.11 (Homebrew) on 127.0.0.1:55517.

## What was run and what was not

| Item | Status | Detail |
|---|---|---|
| Backend pytest (unit, API, DB) | **Passed** | 96 passed: 73 need no database, 23 use `p07_test` on native PostgreSQL 17 |
| Frontend `tsc --noEmit` | **Passed** | Exit 0 |
| Frontend Vitest (logic and content) | **Passed** | 16 passed (`npm test`, node environment) |
| Frontend Vitest (DOM component tests) | **Passed from a colon-free copy** | 3 passed (`npm run test:dom`). See the note below |
| Frontend `npm run build` | **Passed** | Vite production build |
| Playwright end-to-end and screenshots | **Passed** | 3 passed against the native stack |
| Docker engine | **Not responding** | `docker info` timed out or failed; Docker Desktop was not restarted again |
| `docker compose config --quiet` | **Passed** | Offline validation only; no daemon needed |
| `docker compose up --build -d` | **Not run** | Engine not responding. Compose images were not built |
| `/health/ready` through Compose | **Not run** | Readiness was checked natively: `/health/ready` on the native API returned ready |
| Live Azure OpenAI | **Not verified** | Azure not reachable from this workspace. Fixture mode only |
| Azure Bicep compile and deploy | **Not verified** | `az` and Bicep CLI not run; template is a reviewed starting point |
| Jaeger trace query | **Not verified** | Spans are emitted in code; no collector was running |
| Load test | **Not run** | `eval/results.json` covers six in-process scenarios only |

### Note on the jsdom component tests

Vitest's jsdom environment fails to load when the project path contains a colon. This folder is
named `2.Volume-5: Engineering Agentic AI- ...`, so the DOM suite (`npm run test:dom`) was run from
a copy in a colon-free directory, where it passed. The default `npm test` avoids jsdom and runs the
logic and content tests in place.

## Native run steps used

```sh
# Local database: PostgreSQL 17 cluster on 127.0.0.1:55517, database p07 and p07_test
psql -h 127.0.0.1 -p 55517 -U p07 -d p07 -f deploy/init.sql

# Backend (port 8207; port 8000 was in use by another project)
cd backend && DATABASE_URL=... AUTH_KEYS=... uvicorn app.main:app --host 127.0.0.1 --port 8207

# Backend tests
cd backend && TEST_DATABASE_URL='postgresql+asyncpg://p07:<pw>@127.0.0.1:55517/p07_test' python -m pytest -q

# Frontend
cd frontend && node node_modules/typescript/bin/tsc --noEmit
cd frontend && npm test && npm run build
cd frontend && P07_API_UPSTREAM=http://127.0.0.1:8207 node node_modules/vite/bin/vite.js preview --port 5207 --strictPort
cd frontend && P07_API_KEY=<from .env> P07_BASE_URL=http://127.0.0.1:5207 node node_modules/@playwright/test/cli.js test

# Regression evaluation
cd backend && python ../eval/run_eval.py          # 6/6 scenarios matched

# OpenAPI export from the running API
curl -s http://127.0.0.1:8207/openapi.json > api/openapi.json   # reformatted, 11 operations
```

## Acceptance criteria (PRD section 12) mapped to tests

| Criterion | Status | Evidence |
|---|---|---|
| Setup and execution work from a clean checkout using documented commands | Partly | Native commands above ran. Compose `up` not run (engine not responding) |
| API contracts and configuration are versioned | Met | `test_responses_carry_contract_policy_and_trace_identifiers` (contract `p07.run/v1`, policy version); `test_draft_rejects_extra_keys_and_empty_claims`; OpenAPI in `api/openapi.json` |
| At least 10 positive, negative and boundary tests | Met | 96 backend tests. Boundaries: `test_max_rounds_boundaries[0,1,5,6]`, `test_token_budget_boundaries[255,256,16384,16385]`, `test_deadline_boundary_stops_when_elapsed_equals_timeout`, `test_token_budget_boundary_stops_when_spent_equals_budget`, `test_round_limit_boundary_escalates_on_last_round`, `test_evidence_list_is_bounded_to_eight_items`; negatives: `test_evidence_id_pattern_rejects_bad_ids`, `test_control_characters_in_evidence_are_rejected`, `test_duplicate_evidence_ids_are_rejected`, `test_unknown_fields_are_rejected`, `test_wrong_key_is_401`, `test_missing_idempotency_key_is_rejected` |
| Authorization and tenant isolation tests pass | Met | `test_other_tenant_cannot_read_a_run_and_gets_404`, `test_run_list_is_scoped_to_the_callers_tenant`, `test_body_tenant_must_match_the_key`, `test_engineer_cannot_read_audit_or_metrics`, `test_operator_audit_records_submission_replay_and_finish` |
| Timeout, retry and unknown-outcome behaviour demonstrated | Met | `test_one_timeout_is_retried_and_the_run_still_succeeds`, `test_persistent_timeouts_give_unknown_outcome_after_bounded_retries`, `test_non_retryable_failure_is_not_retried`, `test_deadline_stops_a_slow_generator`, `test_persistent_generator_timeout_is_unknown_outcome_not_success`, `test_stale_in_progress_run_is_reported_as_unknown_outcome`, replayed key returns the stored run (`test_replay_with_same_key_and_body_returns_200_and_same_run`) |
| Traces and operational metrics are queryable | Partly | Metrics: `test_metrics_summarise_runs_and_verifier_failures` (`GET /api/v1/metrics`). Traces: run stores `trace_id`; spans are emitted. Jaeger query not verified |
| README includes architecture, local run, test, security and troubleshooting | Met | `README.md`, `docs/architecture.md` |
| Known limitations and deferred production controls are documented | Met | `docs/architecture.md` ("Deferred controls and known limitations"), README |

## PRD functional requirements

| Requirement | Evidence |
|---|---|
| 1. Validated request with tenant, caller, purpose, correlation | `test_valid_run_request_is_accepted`; `purpose` bounds; `X-Request-ID` middleware |
| 2. Execute through explicit, versioned contracts | `p07.run/v1`; `test_new_run_returns_201_with_rounds_citations_and_verdicts` |
| 3. Validate model and external proposals before use | `test_draft_rejects_extra_keys_and_empty_claims`; `test_schema_reports_field_paths_not_values`; `test_schema_fails_when_no_draft_was_produced`; `test_external_remote_failure_fails_closed` |
| 4. Deadlines, budgets, retry limits, cancellation | `test_deadline_stops_a_slow_generator`; `test_token_budget_stops_the_loop_once_spent`; `test_max_retries` bounds in graph tests; cancellation is the whole-run deadline (no client cancel endpoint) |
| 5. Persist state for idempotency, recovery and audit | `test_same_key_with_different_body_is_409_conflict`; `test_stale_in_progress_run_is_reported_as_unknown_outcome`; `test_operator_audit_records_submission_replay_and_finish` |
| 6. Structured result with status, evidence refs, error codes | `test_new_run_returns_201_with_rounds_citations_and_verdicts`; `test_validation_errors_do_not_echo_submitted_text` |
| 7. Health, readiness, operational metrics | `test_readiness_reports_database_and_policy`; `test_metrics_summarise_runs_and_verifier_failures` |
| 8. Deterministic fixtures and replayable scenarios | Six scenarios in `fixtures/scenarios.json`, replayed by `eval/run_eval.py` (6/6); scenario parameters in every run |

## Adversarial and failure tests

| Case | Test |
|---|---|
| Prompt injection in evidence | `test_injected_evidence_is_quarantined_and_recorded`, `test_instruction_like_evidence_is_quarantined_and_clean_evidence_is_not` |
| Draft echoes injected instructions | `test_injection_verifier_blocks_echoed_instructions` |
| Draft cites quarantined evidence | `test_injection_verifier_blocks_quarantined_citation`, `test_citation_treats_quarantined_evidence_as_unknown` |
| Fabricated citation | `test_citation_flags_fabricated_id` |
| Credential and personal data in a draft | `test_policy_flags_absolute_claims_and_personal_data_without_echoing_them`, `test_policy_flags_credential_like_string` |
| Control characters and oversized input | `test_control_characters_in_evidence_are_rejected`, `test_evidence_list_is_bounded_to_eight_items` |
| Malformed model output | `test_schema_reports_field_paths_not_values` |
| Verifier crash | `test_crashing_verifier_fails_closed_with_fixed_code` |
| Unreachable external evaluator | `test_external_remote_failure_fails_closed` |
| Cross-tenant access | `test_other_tenant_cannot_read_a_run_and_gets_404` |
| Non-allowlisted code module | `test_code_endpoint_serves_only_allowlisted_modules` |
| Error text leaking into responses | `test_validation_errors_do_not_echo_submitted_text` |

## Historical screenshots

Eight PNGs in `docs/screenshots/`, captured from the native stack with Playwright at 1440 px width
(plus a 390 px phone view of the connect screen): `verification-loop.png`, `revision-history.png`,
`run-history.png`, `knowledge-base.png`, `code-explained.png`, `api-explorer.png`,
`understanding.png`, `mobile-connect.png`.

## Historical gaps before the current container campaign

- Compose `up`, readiness through nginx, and the Playwright run against the Compose UI.
- Live Azure runs with real drafts, quota and cost checks.
- Load test with a declared concurrency and workload distribution.
- A versioned, larger evaluation dataset with model-quality scoring.
