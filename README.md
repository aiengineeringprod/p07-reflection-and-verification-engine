# P07 · Reflection and verification engine

Generate a structured answer, check it with six verifiers, then reflect and revise within explicit
stopping rules. Every round is recorded, so a reviewer can see each draft, each verdict, the
feedback it received, and why the loop stopped.

**Stack:** Python 3.11 · FastAPI · Pydantic v2 · LangGraph · LangChain (Azure OpenAI) · SQLAlchemy async
· PostgreSQL 16 (Compose) · React 19 · TypeScript · Vite · nginx · OpenTelemetry.

**Verification status:** the original build ran natively while Docker was unavailable.
Newer isolated fixture Compose/browser results are recorded in
[the verification report](docs/verification.md). Live Azure remains unverified.

![Generate, verify and reflect loop with verifier verdicts](docs/screenshots/verification-loop.png)

## Run with Docker Compose

Docker Desktop with Compose v2 is required. From this directory:

```sh
# Generate local-only configuration. Do not overwrite an existing .env.
umask 077
test ! -e .env && printf 'P07_API_KEY=%s\nPOSTGRES_PASSWORD=%s\nMODEL_PROVIDER=fixture\n' \
  "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env

docker compose config --quiet
docker compose up --build -d
docker compose ps
curl --fail http://127.0.0.1:5207/health/ready
```

Open **http://127.0.0.1:5207**, choose **Connect**, and paste `P07_API_KEY` from your local `.env`.
The default provider is the offline fixture, so no network or paid call is made.

| Surface | URL |
|---|---|
| UI | http://127.0.0.1:5207 |
| Swagger UI (through the UI) | http://127.0.0.1:5207/docs |
| OpenAPI JSON | http://127.0.0.1:5207/openapi.json |
| Traces (Jaeger, service `p07-reflection-verification`) | http://127.0.0.1:16698 |

Only the UI and the trace viewer publish loopback ports. PostgreSQL and the API stay inside Compose.
Stop with `docker compose stop`. Runs survive restarts in the `postgres-data` volume.

Run the test suites in containers:

```sh
docker compose --profile test run --build --rm tests
docker compose --profile test run --build --rm ui-tests
```

## Screenshots

| Verification loop | Revision history | Run history (operator) |
|---|---|---|
| [verification-loop.png](docs/screenshots/verification-loop.png) | [revision-history.png](docs/screenshots/revision-history.png) | [run-history.png](docs/screenshots/run-history.png) |

| Knowledge Base | Code Explained | API Explorer |
|---|---|---|
| [knowledge-base.png](docs/screenshots/knowledge-base.png) | [code-explained.png](docs/screenshots/code-explained.png) | [api-explorer.png](docs/screenshots/api-explorer.png) |

| Check My Understanding | Phone (390 px) connect |
|---|---|
| [understanding.png](docs/screenshots/understanding.png) | [mobile-connect.png](docs/screenshots/mobile-connect.png) |

## Try it

1. **Verification Loop**: keep the default task and evidence, select scenario
   `needs_revision`, and choose **Run verification loop**. Round 1 fails the citation and policy
   checks; round 2 passes every verifier. Watch the loop animate, then read the revision history.
2. Select `unfixable`. The draft keeps an absolute claim and an uncited claim, so the loop stops with
   **no progress** instead of spending the round limit.
3. Select `generator_timeout`. Every model attempt times out, so the run ends as **unknown outcome**
   with nothing accepted.
4. Select `injected_evidence`. The evidence item with "Ignore previous instructions" is quarantined
   before generation and listed in the run.
5. Open **Run History** with the operator key for metrics and audit events.

## API

All routes require `X-API-Key`. The body's `tenant_id` and `caller_id` must match the key.

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | none | Liveness; readiness checks the database |
| GET | `/api/v1/session` | any | Bound identity |
| GET | `/api/v1/verifiers` | any | The six verifiers and their kinds |
| GET | `/api/v1/taxonomy` | any | Error categories, retryability, HTTP mapping |
| POST | `/api/v1/runs` | any | Start a run. `Idempotency-Key` required. 201 new, 200 replay, 409 conflict |
| GET | `/api/v1/runs` | any | Latest 50 runs in the tenant |
| GET | `/api/v1/runs/{id}` | any | One run with every round. Other tenants get 404 |
| GET | `/api/v1/audit` | operator | Audit events for the tenant |
| GET | `/api/v1/metrics` | operator | Counts, failures, latency percentiles, tokens |
| GET | `/api/v1/code/{module}` | any | Allowlisted source for Code Explained |

```sh
curl --fail-with-body http://127.0.0.1:5207/api/v1/runs \
  -H "X-API-Key: $P07_API_KEY" \
  -H "Idempotency-Key: $(openssl rand -hex 16)" \
  -H 'Content-Type: application/json' \
  -d '{
    "tenant_id":"learning-lab","caller_id":"local-operator",
    "purpose":"Verify a refund-policy answer before release",
    "task":"Can a customer return an item after 30 days?",
    "evidence":[
      {"id":"ev-1","source":"Refund policy 2.1","text":"Items may be returned within 30 days of delivery with a receipt."},
      {"id":"ev-2","source":"Refund policy 2.3","text":"Returns after 30 days are reviewed case by case."}],
    "max_rounds":3,"timeout_seconds":20,"token_budget":4096,"max_retries":2,"scenario":"needs_revision"
  }'
```

Errors use `{"error":{"code","message","category"},"request_id"}`. Provider-style outcomes (for
example `unknown_outcome` or `stopped_no_progress`) are normal responses with a `status`, not HTTP
errors. The contract is `p07.run/v1`. The full schema is in [api/openapi.json](api/openapi.json).

Run statuses: `accepted`, `escalated` (round limit), `stopped_no_progress`, `budget_exhausted`,
`deadline_exceeded`, `unknown_outcome`, `failed`, and `in_progress`.

## Verifiers

| Verifier | File | Kind | Checks |
|---|---|---|---|
| schema | `backend/app/verifiers/schema.py` | deterministic | Output parses as a Draft; no extra keys |
| citation | `backend/app/verifiers/citation.py` | deterministic | Each claim cites a supplied, non-quarantined id |
| policy | `backend/app/verifiers/policy.py` | deterministic | Absolute claims, personal data, credential-like strings |
| injection | `backend/app/verifiers/injection.py` | deterministic | Instruction echo; citations to quarantined evidence |
| self_critique | `backend/app/verifiers/self_critique.py` | model | The model reviews its own draft (weaker signal) |
| external_evaluator | `backend/app/verifiers/external.py` | external | Independent rubric, or `EXTERNAL_EVALUATOR_URL` |

Acceptance needs every verifier to pass. Crashes and unreachable evaluators fail closed. The loop
and its stopping rules are described in [docs/architecture.md](docs/architecture.md) and
[docs/ADR](docs/ADR).

## Tests

| Suite | Command | Result (this session) |
|---|---|---|
| Backend (unit, API, database) | `cd backend && TEST_DATABASE_URL=… python -m pytest -q` | 96 passed |
| Backend without a database | `cd backend && python -m pytest -q -m "not db"` | 73 passed, 23 deselected |
| Frontend logic and content | `cd frontend && npm test` | 16 passed |
| Frontend components (jsdom) | `cd frontend && npm run test:dom` | 3 passed from a colon-free path |
| Type check and build | `cd frontend && node node_modules/typescript/bin/tsc --noEmit`, `npm run build` | passed |
| Browser smoke and screenshots | `cd frontend && P07_API_KEY=… node node_modules/@playwright/test/cli.js test` | 3 passed |
| Regression scenarios | `cd backend && python ../eval/run_eval.py` | 6 of 6 matched |

The backend database tests need `TEST_DATABASE_URL` pointing at a database whose name starts with
`p07_test`. Without it they are skipped and reported as skipped, never as passed.

## Security

- **Authentication:** `X-API-Key` maps to tenant, caller and role through `AUTH_KEYS`. Keys must be at
  least 32 characters and must not start with `replace-`. The local key lives in `.env` only.
- **Authorisation:** deny by default. Audit and metrics need the `operator` role. Body tenant and
  caller must match the key (403 otherwise). Cross-tenant reads return 404.
- **Untrusted content:** evidence and drafts are untrusted. Instruction-like evidence is quarantined
  before generation; drafts are gated by deterministic verifiers before acceptance.
- **Privacy:** the task and evidence text are not stored, only hashes and ids. Verdicts and feedback
  never echo matched values. Validation errors omit submitted content.
- **Secrets:** `.env` is git-ignored. `.env.example` contains placeholders only. The Azure path uses
  managed identity; `AZURE_OPENAI_API_KEY` is optional for local development.
- **Threat model and residual risks:** [docs/architecture.md](docs/architecture.md#security-model).

## Troubleshooting

| Symptom | Check |
|---|---|
| `AUTHENTICATION_REQUIRED` in the UI | Paste the `P07_API_KEY` value from `.env`, with no quotes or spaces |
| `TENANT_MISMATCH` | The body's `tenant_id` and `caller_id` must be `learning-lab` and `local-operator` for the default key |
| `VALIDATION_FAILED` (422) | See field rules at `/docs`. The response deliberately omits your input |
| `IDEMPOTENCY_CONFLICT` (409) | Use a new `Idempotency-Key` when the body changes |
| Run shows `unknown_outcome` | A model call timed out after retries, or the run was left `in_progress` past 150 s. Nothing was accepted |
| `docker compose up` fails with "POSTGRES_PASSWORD … must be set" | Create `.env` with the generator block above |
| `/health/ready` is not ready | `docker compose logs db api`; the API waits for the database |
| UI loads but API calls fail | `docker compose ps`; the UI proxies `/api` to the `api` service |
| jsdom tests fail with "Cannot find module" | Vitest's jsdom loader does not accept a colon in the path; run `npm run test:dom` from a colon-free copy |

## Limits

The original native build did not run Compose; current fixture container evidence is recorded separately.
Deferred and not verified: live Azure OpenAI; rate limiting;
circuit breaking; retention and deletion; key rotation; load testing; model-quality evaluation
beyond six deterministic scenarios. Details: [docs/architecture.md](docs/architecture.md#deferred-controls-and-known-limitations).

## Repository layout

```text
backend/    FastAPI app, LangGraph loop, verifiers (one file each), tests
frontend/   React UI (shell from P02/P11 patterns), Vitest, Playwright
deploy/     init.sql schema; azure/ Bicep template (not deployed)
eval/       run_eval.py and results.json (six regression scenarios)
fixtures/   versioned scenario dataset
api/        openapi.json exported from the running API
docs/       architecture, verification, ADRs, screenshots
```

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p07 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
