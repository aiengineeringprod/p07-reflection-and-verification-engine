"""Application service: idempotency, quarantine, orchestration, persistence and audit.

Tenant identity comes only from the authenticated principal, never from model output.
"""
from __future__ import annotations  # defers annotations: a class in this module defines a method named list

import asyncio
import hashlib
import json
import statistics
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from .config import CONTRACT_VERSION, Settings
from .contracts import (
    DomainError,
    EvidenceItem,
    MetricsSnapshot,
    Principal,
    RunRequest,
    RunResponse,
)
from .orchestration.graph import RunInput, build_graph
from .store import Store
from .telemetry import tracer
from .verifiers import find_injection_markers

STALE_ERROR = {
    "category": "unknown_remote_outcome",
    "code": "STALE_IN_PROGRESS",
    "message": "Run was left in progress past the stale window; outcome is unknown",
}


def request_fingerprint(body: RunRequest) -> str:
    canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def quarantine_evidence(evidence: list[EvidenceItem]) -> set[str]:
    """Instruction-like evidence is quarantined before generation, and the audit log records it."""
    return {item.id for item in evidence if find_injection_markers(item.text)}


def _iso(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    return json.loads(value) if isinstance(value, str) else value


def to_response(row: dict[str, Any], rounds: list[dict[str, Any]], stale: bool) -> RunResponse:
    status = row["status"]
    error = None
    if row.get("error_category"):
        error = {
            "category": row["error_category"],
            "code": row["error_code"],
            "message": row["error_message"],
        }
    if stale and status == "in_progress":
        status = "unknown_outcome"
        error = STALE_ERROR
    return RunResponse(
        contract=CONTRACT_VERSION,
        id=str(row["id"]),
        tenant_id=row["tenant_id"],
        caller_id=row["caller_id"],
        purpose=row["purpose"],
        status=status,
        stop_reason=row["stop_reason"],
        rounds_used=row["rounds_used"] or len(rounds),
        max_rounds=row["max_rounds"],
        final_answer=row["final_answer"],
        final_citations=_json(row["final_citations"], []),
        tokens_used=row["tokens_used"] or 0,
        token_budget=row["token_budget"],
        timeout_seconds=row["timeout_seconds"],
        max_retries=row["max_retries"],
        scenario=row["scenario"],
        idempotency_key=row["idempotency_key"],
        request_fingerprint=row["request_fingerprint"],
        task_sha256=row["task_sha256"],
        task_chars=row["task_chars"],
        evidence_ids=_json(row["evidence_ids"], []),
        quarantined_evidence=_json(row["quarantined_evidence"], []),
        policy_version=row["policy_version"],
        duration_ms=row["duration_ms"],
        error=error,
        created_at=_iso(row["created_at"]),
        updated_at=_iso(row["updated_at"]),
        rounds=[_round(r) for r in rounds],
        trace_id=row["trace_id"],
    )


def _round(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "round_no": r["round_no"],
        "draft": _json(r["draft"], None),
        "draft_valid": r["draft_valid"],
        "verdicts": _json(r["verdicts"], []),
        "passed": r["passed"],
        "issue_count": r["issue_count"],
        "feedback": _json(r["feedback"], []),
        "reflection": r["reflection"],
        "tokens_used": r["tokens_used"],
        "decision": r["decision"],
    }


class Orchestrator:
    """Owns one service instance: store, model adapter and verifier registry."""

    def __init__(self, settings: Settings, store: Store, adapter, verifiers: list):
        self.settings = settings
        self.store = store
        self.adapter = adapter
        self.verifiers = verifiers

    async def submit(self, principal: Principal, body: RunRequest, idem_key: str) -> tuple[RunResponse, bool]:
        """Returns (run, created). created is False for an idempotent replay."""
        with tracer.start_as_current_span("p07.ingress") as span:
            span.set_attribute("p07.tenant_id", principal.tenant_id)
            fingerprint = request_fingerprint(body)
            existing = await self.store.find_by_key(principal.tenant_id, idem_key)
            if existing:
                if existing["request_fingerprint"] != fingerprint:
                    raise DomainError(
                        "conflict",
                        "IDEMPOTENCY_CONFLICT",
                        "Idempotency-Key was already used with a different request",
                    )
                await self.store.audit(
                    principal.tenant_id,
                    existing["id"],
                    principal.caller_id,
                    "run.replayed",
                    "idempotent_replay",
                )
                return await self.get(principal, str(existing["id"])), False

            run_id = uuid.uuid4()
            quarantined = quarantine_evidence(body.evidence)
            span_trace = format(span.get_span_context().trace_id, "032x")
            created = await self.store.create_run(
                {
                    "id": run_id,
                    "tenant_id": principal.tenant_id,
                    "caller_id": principal.caller_id,
                    "purpose": body.purpose,
                    "idempotency_key": idem_key,
                    "request_fingerprint": fingerprint,
                    "task_sha256": hashlib.sha256(body.task.encode()).hexdigest(),
                    "task_chars": len(body.task),
                    "evidence_ids": [item.id for item in body.evidence],
                    "quarantined_evidence": sorted(quarantined),
                    "max_rounds": body.max_rounds,
                    "token_budget": body.token_budget,
                    "timeout_seconds": body.timeout_seconds,
                    "max_retries": body.max_retries,
                    "scenario": body.scenario,
                    "trace_id": span_trace,
                }
            )
            if not created:
                raise DomainError(
                    "conflict",
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency-Key was used by a concurrent request",
                )
            await self.store.audit(
                principal.tenant_id, run_id, principal.caller_id, "run.submitted", "in_progress"
            )
            for evidence_id in sorted(quarantined):
                await self.store.audit(
                    principal.tenant_id,
                    run_id,
                    principal.caller_id,
                    "evidence.quarantined",
                    evidence_id,
                )

        outcome = await self._execute(body, quarantined)
        with tracer.start_as_current_span("p07.persist"):
            await self.store.finish_run(run_id, principal.tenant_id, outcome["row"], outcome["rounds"])
            await self.store.audit(
                principal.tenant_id,
                run_id,
                principal.caller_id,
                "run.finished",
                outcome["row"]["status_label"],
            )
        return await self.get(principal, str(run_id)), True

    async def _execute(self, body: RunRequest, quarantined: set[str]) -> dict[str, Any]:
        run = RunInput(
            task=body.task,
            evidence=body.evidence,
            quarantined=quarantined,
            max_rounds=min(body.max_rounds, self.settings.max_rounds_limit),
            timeout_seconds=body.timeout_seconds,
            token_budget=body.token_budget,
            max_retries=body.max_retries,
            scenario=body.scenario,
        )
        graph, _ = build_graph(
            adapter=self.adapter, verifiers=self.verifiers, settings=self.settings, run=run
        )
        state_in = {
            "round_no": 0,
            "feedback": [],
            "previous_issue_count": None,
            "tokens_used": 0,
            "attempts_made": 0,
            "rounds": [],
        }
        began = time.monotonic()
        try:
            with tracer.start_as_current_span("p07.run"):
                state = await asyncio.wait_for(
                    graph.ainvoke(state_in, {"recursion_limit": 80}),
                    timeout=body.timeout_seconds + 1.0,
                )
        except TimeoutError:
            state = {
                "rounds": [],
                "status": "deadline_exceeded",
                "stop_reason": "deadline_exceeded",
                "tokens_used": 0,
            }
        terminal = state.get("terminal") or {}
        error = terminal.get("error") if terminal else None
        status = state.get("status", "failed")
        if status == "failed":
            error = {
                "category": "internal",
                "code": "INTERNAL_FAILURE",
                "message": "Unexpected local failure",
            }
        rounds = state.get("rounds", [])
        row = {
            "status": status,
            "status_label": status,
            "stop_reason": state.get("stop_reason"),
            "rounds_used": len(rounds),
            "tokens_used": state.get("tokens_used", 0),
            "final_answer": state.get("final_answer"),
            "final_citations": state.get("final_citations", []),
            "error_category": error["category"] if error else None,
            "error_code": error["code"] if error else None,
            "error_message": error["message"] if error else None,
            "duration_ms": round((time.monotonic() - began) * 1000, 3),
        }
        return {"row": row, "rounds": rounds}

    async def get(self, principal: Principal, run_id: str) -> RunResponse:
        try:
            parsed = uuid.UUID(run_id)
        except ValueError as exc:
            raise DomainError("not_found", "RUN_NOT_FOUND", "Run not found") from exc
        row = await self.store.get_run(principal.tenant_id, parsed)
        if row is None:
            raise DomainError("not_found", "RUN_NOT_FOUND", "Run not found")
        stale = row["status"] == "in_progress" and self.store.is_stale(row["updated_at"])
        return to_response(row, row["rounds"], stale)

    async def list(self, principal: Principal) -> list[RunResponse]:
        rows = await self.store.list_runs(principal.tenant_id)
        out = []
        for row in rows:
            stale = row["status"] == "in_progress" and self.store.is_stale(row["updated_at"])
            out.append(to_response(row, [], stale))
        return out

    async def metrics(self, principal: Principal) -> MetricsSnapshot:
        runs, rounds = await self.store.metrics_rows(principal.tenant_id)
        by_status: dict[str, int] = {}
        for run in runs:
            by_status[run["status"]] = by_status.get(run["status"], 0) + 1
        failures: dict[str, int] = {}
        for record in rounds:
            for verdict in _json(record["verdicts"], []):
                if not verdict["passed"]:
                    failures[verdict["verifier"]] = failures.get(verdict["verifier"], 0) + 1
        durations = sorted(r["duration_ms"] for r in runs if r["duration_ms"] is not None)

        def pct(p: float) -> float | None:
            if not durations:
                return None
            if len(durations) == 1:
                return round(durations[0], 3)
            return round(statistics.quantiles(durations, n=100, method="inclusive")[int(p) - 1], 3)

        return MetricsSnapshot(
            tenant_id=principal.tenant_id,
            runs_total=len(runs),
            runs_by_status=by_status,
            rounds_total=sum(r["rounds_used"] or 0 for r in runs),
            verifier_failures=failures,
            latency_ms_p50=pct(50),
            latency_ms_p95=pct(95),
            latency_ms_p99=pct(99),
            tokens_total=sum(r["tokens_used"] or 0 for r in runs),
        )
