"""Versioned request, response and verdict contracts for the reflection engine (p07.run/v1)."""

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION = "p07.run/v1"
POLICY_VERSION = "p07-policy/2026.12"

ErrorCategory = Literal[
    "validation",
    "authentication",
    "authorization",
    "not_found",
    "conflict",
    "rate_limit",
    "dependency_timeout",
    "unknown_remote_outcome",
    "internal",
]
RunStatus = Literal[
    "in_progress",
    "accepted",
    "escalated",
    "stopped_no_progress",
    "budget_exhausted",
    "deadline_exceeded",
    "unknown_outcome",
    "failed",
]
Scenario = Literal[
    "none",
    "needs_revision",
    "unfixable",
    "injected_evidence",
    "generator_timeout_once",
    "generator_timeout",
]
VerifierKind = Literal["deterministic", "model", "external"]

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

ERROR_TAXONOMY: list[dict[str, Any]] = [
    {
        "category": "validation",
        "retryable": False,
        "http_status": 422,
        "meaning": "The request body or a field failed validation. Nothing was executed.",
    },
    {
        "category": "authentication",
        "retryable": False,
        "http_status": 401,
        "meaning": "No valid X-API-Key was presented.",
    },
    {
        "category": "authorization",
        "retryable": False,
        "http_status": 403,
        "meaning": "The key is valid but its tenant or role does not allow this action.",
    },
    {
        "category": "not_found",
        "retryable": False,
        "http_status": 404,
        "meaning": "The run does not exist in the caller's tenant. Other tenants get the same answer.",
    },
    {
        "category": "conflict",
        "retryable": False,
        "http_status": 409,
        "meaning": "Idempotency-Key was reused with a different request body.",
    },
    {
        "category": "rate_limit",
        "retryable": True,
        "http_status": 429,
        "meaning": "Reserved for the gateway rate limit. Not enforced inside this service (deferred).",
    },
    {
        "category": "dependency_timeout",
        "retryable": True,
        "http_status": 504,
        "meaning": "A model or evaluator call exceeded its per-call deadline after bounded retries.",
    },
    {
        "category": "unknown_remote_outcome",
        "retryable": False,
        "http_status": 200,
        "meaning": "A run was left in progress past the stale window, or a remote call timed out. The "
        "outcome is unknown; reconcile before retrying. Reported as run status, not HTTP error.",
    },
    {
        "category": "internal",
        "retryable": False,
        "http_status": 500,
        "meaning": "Unexpected local failure. The message is fixed and carries no detail.",
    },
]

HTTP_STATUS = {entry["category"]: entry["http_status"] for entry in ERROR_TAXONOMY}


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=64)
    caller_id: str = Field(min_length=1, max_length=64)
    role: Literal["engineer", "operator"]


class DomainError(Exception):
    """A normalised error that maps to the {"error": {...}, "request_id": ...} envelope."""

    def __init__(self, category: ErrorCategory, code: str, message: str):
        self.category = category
        self.code = code
        self.message = message
        super().__init__(f"{category}:{code}")


class ErrorBody(BaseModel):
    code: str
    message: str
    category: ErrorCategory | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class EvidenceItem(BaseModel):
    """One piece of retrieved or supplied evidence. Treated as untrusted content."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(description="Stable citation identifier, for example ev-1.", examples=["ev-1"])
    source: str = Field(min_length=1, max_length=120, examples=["Refund policy, section 2"])
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("id")
    @classmethod
    def valid_id(cls, value: str) -> str:
        if not ID_PATTERN.match(value):
            raise ValueError("evidence id must be lowercase letters, digits, '-' or '_'")
        return value

    @field_validator("text", "source")
    @classmethod
    def no_control_chars(cls, value: str) -> str:
        if CONTROL_CHARS.search(value):
            raise ValueError("control characters are not allowed")
        return value


class RunRequest(BaseModel):
    """A verification run. tenant_id and caller_id must match the authenticated key."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "learning-lab",
                    "caller_id": "local-engineer",
                    "purpose": "Verify a refund-policy answer before release",
                    "task": "Can a customer return an item after 30 days?",
                    "evidence": [
                        {
                            "id": "ev-1",
                            "source": "Refund policy 2.1",
                            "text": "Items may be returned within 30 days of delivery with a receipt.",
                        },
                        {
                            "id": "ev-2",
                            "source": "Refund policy 2.3",
                            "text": "Returns after 30 days are reviewed case by case.",
                        },
                    ],
                    "max_rounds": 3,
                    "timeout_seconds": 20,
                    "token_budget": 4096,
                    "max_retries": 2,
                    "scenario": "needs_revision",
                }
            ]
        },
    )

    tenant_id: str = Field(min_length=1, max_length=64, examples=["learning-lab"])
    caller_id: str = Field(min_length=1, max_length=64, examples=["local-engineer"])
    purpose: str = Field(min_length=5, max_length=200)
    task: str = Field(min_length=5, max_length=1000)
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=8)
    max_rounds: int = Field(default=3, ge=1, le=5, description="Generate-verify-reflect rounds.")
    timeout_seconds: float = Field(default=20.0, ge=0.5, le=60.0, description="Whole-run deadline.")
    token_budget: int = Field(default=4096, ge=256, le=16384)
    max_retries: int = Field(default=2, ge=0, le=3, description="Retries per model call.")
    scenario: Scenario = Field(default="none", description="Fixture-only fault or content scenario.")

    @field_validator("task", "purpose")
    @classmethod
    def no_control_chars(cls, value: str) -> str:
        if CONTROL_CHARS.search(value):
            raise ValueError("control characters are not allowed")
        return value

    @model_validator(mode="after")
    def unique_evidence_ids(self) -> "RunRequest":
        ids = [item.id for item in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence ids must be unique")
        return self


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=400)
    citations: list[str] = Field(default_factory=list, max_length=8)


class Draft(BaseModel):
    """The structured proposal a model must return. Validated before any verifier uses it."""

    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=800)
    claims: list[Claim] = Field(min_length=1, max_length=8)


class Issue(BaseModel):
    code: str
    message: str
    severity: Literal["blocking", "advisory"] = "blocking"


class Verdict(BaseModel):
    verifier: str
    kind: VerifierKind
    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    issues: list[Issue] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class RoundRecord(BaseModel):
    round_no: int
    draft: dict[str, Any] | None
    draft_valid: bool
    verdicts: list[Verdict]
    passed: bool
    issue_count: int
    feedback: list[str]
    reflection: str | None
    tokens_used: int
    decision: str


class RunResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "contract": CONTRACT_VERSION,
                    "id": "3f1c2b8e-0000-4000-8000-000000000001",
                    "status": "accepted",
                    "stop_reason": "all_verifiers_passed",
                    "rounds_used": 2,
                    "max_rounds": 3,
                    "final_answer": "Items can be returned within 30 days [ev-1].",
                    "final_citations": ["ev-1"],
                    "tokens_used": 512,
                    "token_budget": 4096,
                    "duration_ms": 14.2,
                    "error": None,
                }
            ]
        }
    )

    contract: str = CONTRACT_VERSION
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    status: RunStatus
    stop_reason: str | None
    rounds_used: int
    max_rounds: int
    final_answer: str | None
    final_citations: list[str]
    tokens_used: int
    token_budget: int
    timeout_seconds: float
    max_retries: int
    scenario: Scenario
    idempotency_key: str
    request_fingerprint: str
    task_sha256: str
    task_chars: int
    evidence_ids: list[str]
    quarantined_evidence: list[str]
    policy_version: str
    duration_ms: float | None
    error: ErrorBody | None
    created_at: datetime
    updated_at: datetime
    rounds: list[RoundRecord] = Field(default_factory=list)
    trace_id: str | None = None


class VerifierInfo(BaseModel):
    name: str
    kind: VerifierKind
    blocking: bool
    description: str


class TaxonomyEntry(BaseModel):
    category: str
    retryable: bool
    http_status: int
    meaning: str


class SessionInfo(BaseModel):
    tenant_id: str
    caller_id: str
    role: Literal["engineer", "operator"]


class AuditEvent(BaseModel):
    id: int
    tenant_id: str
    run_id: str | None
    actor: str
    action: str
    outcome: str
    policy_version: str
    created_at: datetime


class MetricsSnapshot(BaseModel):
    tenant_id: str
    runs_total: int
    runs_by_status: dict[str, int]
    rounds_total: int
    verifier_failures: dict[str, int]
    latency_ms_p50: float | None
    latency_ms_p95: float | None
    latency_ms_p99: float | None
    tokens_total: int
