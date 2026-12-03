import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Body, Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from . import service
from .config import CONTRACT_VERSION, POLICY_VERSION, Settings
from .contracts import (
    ERROR_TAXONOMY,
    HTTP_STATUS,
    AuditEvent,
    DomainError,
    ErrorResponse,
    MetricsSnapshot,
    Principal,
    RunRequest,
    RunResponse,
    SessionInfo,
    TaxonomyEntry,
    VerifierInfo,
)
from .providers import build_adapter
from .store import Store
from .telemetry import configure_tracing
from .verifiers import build_verifiers

logger = logging.getLogger("p07")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
PACKAGE_DIR = Path(__file__).resolve().parent

SOURCE_MODULES = {
    "contracts": "contracts.py",
    "config": "config.py",
    "errors": "errors.py",
    "service": "service.py",
    "store": "store.py",
    "providers": "providers.py",
    "graph": "orchestration/graph.py",
    "stop_rules": "orchestration/stop_rules.py",
    "feedback": "orchestration/feedback.py",
    "verifier_base": "verifiers/base.py",
    "verifier_schema": "verifiers/schema.py",
    "verifier_citation": "verifiers/citation.py",
    "verifier_policy": "verifiers/policy.py",
    "verifier_injection": "verifiers/injection.py",
    "verifier_self_critique": "verifiers/self_critique.py",
    "verifier_external": "verifiers/external.py",
    "main": "main.py",
}

VERIFIER_CATALOGUE = [
    VerifierInfo(
        name="schema",
        kind="deterministic",
        blocking=True,
        description="Model output must parse as a Draft with no extra keys.",
    ),
    VerifierInfo(
        name="citation",
        kind="deterministic",
        blocking=True,
        description="Every claim cites a supplied, non-quarantined evidence id.",
    ),
    VerifierInfo(
        name="policy",
        kind="deterministic",
        blocking=True,
        description="Blocks absolute claims, personal identifiers and credential-like strings.",
    ),
    VerifierInfo(
        name="injection",
        kind="deterministic",
        blocking=True,
        description="Blocks drafts that echo instructions from evidence.",
    ),
    VerifierInfo(
        name="self_critique",
        kind="model",
        blocking=True,
        description="The model reviews its own draft. Weaker than the deterministic gates.",
    ),
    VerifierInfo(
        name="external_evaluator",
        kind="external",
        blocking=True,
        description="Independent rubric, or a remote evaluator when configured. Fails closed.",
    ),
]


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError("authentication", "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[\w.-]+$",
        description="Client-generated key. Reuse with the same body to replay; a different body gets 409.",
        examples=["run-2026-12-03-refund-01"],
    ),
]


def _operator(principal: Principal) -> Principal:
    if principal.role != "operator":
        raise DomainError("authorization", "ROLE_REQUIRED", "This operation needs the operator role")
    return principal


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        app.state.settings = configured
        app.state.store = Store(configured.database_url, configured.stale_after_seconds)
        adapter = build_adapter(configured)
        app.state.adapter = adapter
        app.state.verifiers = build_verifiers(configured, adapter)
        app.state.orchestrator = service.Orchestrator(
            configured, app.state.store, adapter, app.state.verifiers
        )
        tracing = configure_tracing()
        try:
            yield
        finally:
            await app.state.store.close()
            tracing.shutdown()

    app = FastAPI(
        title="P07 | Reflection and Verification Engine",
        version="1.0.0",
        description=(
            "Generate a structured answer, verify it with deterministic, model and external checks, "
            "then reflect and revise within explicit stopping rules. Every run records each round's draft, "
            "verdicts and feedback. All operations need X-API-Key. Tenant and caller in the body must match "
            "the key. Fixture mode is deterministic and offline. Contract: "
            f"{CONTRACT_VERSION}; policy {POLICY_VERSION}."
        ),
        lifespan=lifespan,
        openapi_tags=[
            {"name": "Health", "description": "Liveness and readiness."},
            {"name": "Session", "description": "Identity and capability discovery."},
            {"name": "Runs", "description": "Submit and inspect verification runs."},
            {"name": "Governance", "description": "Audit and operational metrics (operator role)."},
            {"name": "Learning", "description": "Allowlisted source for the Code Explained page."},
        ],
    )

    @app.middleware("http")
    async def request_id_header(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        body = ErrorResponse(
            error={"code": exc.code, "message": exc.message, "category": exc.category},
            request_id=request.state.request_id,
        )
        return JSONResponse(status_code=HTTP_STATUS[exc.category], content=body.model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo the submitted values: they can contain evidence or task text.
        body = ErrorResponse(
            error={
                "code": "VALIDATION_FAILED",
                "message": "Request failed validation; see the field rules in /docs",
                "category": "validation",
            },
            request_id=request.state.request_id,
        )
        return JSONResponse(status_code=422, content=body.model_dump())

    @app.get(
        "/health/live",
        tags=["Health"],
        summary="Liveness probe",
        description="Returns 200 while the process is running.",
    )
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get(
        "/health/ready",
        tags=["Health"],
        summary="Readiness probe",
        description="Returns 200 when the database answers a trivial query.",
    )
    async def ready(request: Request):
        try:
            await request.app.state.store.ping()
        except Exception:  # noqa: BLE001 - readiness reports, never leaks the driver message
            body = ErrorResponse(
                error={
                    "code": "DEPENDENCY_UNAVAILABLE",
                    "message": "Database not ready",
                    "category": "internal",
                },
                request_id=request.state.request_id,
            )
            return JSONResponse(status_code=503, content=body.model_dump())
        return {
            "status": "ready",
            "contract": CONTRACT_VERSION,
            "policy": POLICY_VERSION,
            "model_provider": request.app.state.settings.model_provider,
        }

    @app.get(
        "/api/v1/session",
        tags=["Session"],
        response_model=SessionInfo,
        summary="Current identity",
        description="Returns the tenant, caller and role bound to the key.",
    )
    async def session(principal: Identity) -> SessionInfo:
        return SessionInfo(tenant_id=principal.tenant_id, caller_id=principal.caller_id, role=principal.role)

    @app.get(
        "/api/v1/verifiers",
        tags=["Session"],
        response_model=list[VerifierInfo],
        summary="Verifier catalogue",
        description="The verifiers run on every round, in order.",
    )
    async def verifiers(_: Identity) -> list[VerifierInfo]:
        return VERIFIER_CATALOGUE

    @app.get(
        "/api/v1/taxonomy",
        tags=["Session"],
        response_model=list[TaxonomyEntry],
        summary="Error taxonomy",
        description="Categories, retryability and HTTP mapping.",
    )
    async def taxonomy(_: Identity) -> list[TaxonomyEntry]:
        return [TaxonomyEntry(**entry) for entry in ERROR_TAXONOMY]

    @app.post(
        "/api/v1/runs",
        tags=["Runs"],
        response_model=RunResponse,
        status_code=201,
        responses={
            200: {"description": "Idempotent replay of an existing run"},
            409: {"description": "Idempotency-Key reused with a different body"},
        },
        summary="Start a verification run",
        description=(
            "Runs generate, verify and reflect rounds until every verifier passes or a "
            "stopping rule fires. Returns 201 for a new run, 200 for a replay. Provider-style "
            "failures are reported in `status`, not as HTTP errors."
        ),
    )
    async def create_run(
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: IdempotencyKey,
        body: Annotated[RunRequest, Body()],
    ) -> RunResponse:
        if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
            raise DomainError(
                "authorization",
                "TENANT_MISMATCH",
                "Tenant and caller must match the authenticated key",
            )
        run, created = await request.app.state.orchestrator.submit(principal, body, idempotency_key)
        response.status_code = 201 if created else 200
        return run

    @app.get(
        "/api/v1/runs",
        tags=["Runs"],
        response_model=list[RunResponse],
        summary="List recent runs",
        description="Latest 50 runs in the caller's tenant.",
    )
    async def list_runs(request: Request, principal: Identity) -> list[RunResponse]:
        return await request.app.state.orchestrator.list(principal)

    @app.get(
        "/api/v1/runs/{run_id}",
        tags=["Runs"],
        response_model=RunResponse,
        summary="Get one run with its rounds",
        description="Returns the run, every round's draft, verdicts and feedback. Other tenants get 404.",
    )
    async def get_run(run_id: str, request: Request, principal: Identity) -> RunResponse:
        return await request.app.state.orchestrator.get(principal, run_id)

    @app.get(
        "/api/v1/audit",
        tags=["Governance"],
        response_model=list[AuditEvent],
        summary="Audit events (operator)",
        description="Structured audit events for the tenant.",
    )
    async def audit(request: Request, principal: Identity) -> list[AuditEvent]:
        _operator(principal)
        rows = await request.app.state.store.list_audit(principal.tenant_id)
        return [
            AuditEvent(**{**row, "run_id": str(row["run_id"]) if row["run_id"] else None}) for row in rows
        ]

    @app.get(
        "/api/v1/metrics",
        tags=["Governance"],
        response_model=MetricsSnapshot,
        summary="Operational metrics (operator)",
        description="Run counts by status, verifier failure counts, latency percentiles and token totals.",
    )
    async def metrics(request: Request, principal: Identity) -> MetricsSnapshot:
        _operator(principal)
        return await request.app.state.orchestrator.metrics(principal)

    @app.get(
        "/api/v1/code/{module}",
        tags=["Learning"],
        summary="Allowlisted source for learning",
        description="Returns the source of one allowlisted module. Any other name is rejected.",
    )
    async def code(module: str, _: Identity) -> dict[str, str]:
        if module not in SOURCE_MODULES:
            raise DomainError("not_found", "MODULE_NOT_ALLOWED", "Module is not in the allowlist")
        return {
            "module": module,
            "path": f"backend/app/{SOURCE_MODULES[module]}",
            "source": (PACKAGE_DIR / SOURCE_MODULES[module]).read_text(encoding="utf-8"),
        }

    return app


app = create_app()
