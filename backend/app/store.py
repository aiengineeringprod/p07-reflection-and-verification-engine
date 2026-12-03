"""Durable state: runs, rounds and audit events. Every query is scoped by tenant_id."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .config import POLICY_VERSION


class Store:
    def __init__(self, database_url: str, stale_after_seconds: float):
        self._engine: AsyncEngine = create_async_engine(database_url, pool_pre_ping=True, pool_size=5)
        self._stale = timedelta(seconds=stale_after_seconds)

    async def close(self) -> None:
        await self._engine.dispose()

    async def ping(self) -> None:
        async with self._engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def find_by_key(self, tenant_id: str, key: str) -> dict[str, Any] | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text("SELECT * FROM runs WHERE tenant_id = :t AND idempotency_key = :k"),
                        {"t": tenant_id, "k": key},
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row else None

    async def create_run(self, values: dict[str, Any]) -> bool:
        """Insert an in-progress run. Returns False when another request won the idempotency race."""
        params = {
            **values,
            "evidence_ids": json.dumps(values["evidence_ids"]),
            "quarantined_evidence": json.dumps(values["quarantined_evidence"]),
            "final_citations": "[]",
            "policy_version": POLICY_VERSION,
        }
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    text("""
                    INSERT INTO runs (id, tenant_id, caller_id, purpose, status, idempotency_key,
                      request_fingerprint, task_sha256, task_chars, evidence_ids,
                      quarantined_evidence, max_rounds, token_budget, timeout_seconds, max_retries,
                      scenario, final_citations, policy_version, trace_id)
                    VALUES (:id, :tenant_id, :caller_id, :purpose, 'in_progress', :idempotency_key,
                      :request_fingerprint, :task_sha256, :task_chars, CAST(:evidence_ids AS jsonb),
                      CAST(:quarantined_evidence AS jsonb), :max_rounds, :token_budget,
                      :timeout_seconds, :max_retries, :scenario, CAST(:final_citations AS jsonb),
                      :policy_version, :trace_id)
                """),
                    params,
                )
            return True
        except IntegrityError:
            return False

    async def finish_run(
        self, run_id: UUID, tenant_id: str, outcome: dict[str, Any], rounds: list[dict[str, Any]]
    ) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                UPDATE runs SET status = :status, stop_reason = :stop_reason,
                  rounds_used = :rounds_used, tokens_used = :tokens_used,
                  final_answer = :final_answer, final_citations = CAST(:final_citations AS jsonb),
                  error_category = :error_category, error_code = :error_code,
                  error_message = :error_message, duration_ms = :duration_ms, updated_at = now()
                WHERE id = :id AND tenant_id = :tenant_id
            """),
                {
                    **outcome,
                    "id": run_id,
                    "tenant_id": tenant_id,
                    "final_citations": json.dumps(outcome["final_citations"]),
                },
            )
            for record in rounds:
                await conn.execute(
                    text("""
                    INSERT INTO rounds (run_id, round_no, draft, draft_valid, verdicts, passed,
                      issue_count, feedback, reflection, tokens_used, decision)
                    VALUES (:run_id, :round_no, CAST(:draft AS jsonb), :draft_valid,
                      CAST(:verdicts AS jsonb), :passed, :issue_count, CAST(:feedback AS jsonb),
                      :reflection, :tokens_used, :decision)
                """),
                    {
                        "run_id": run_id,
                        "round_no": record["round_no"],
                        "draft": json.dumps(record["draft"]),
                        "draft_valid": record["draft_valid"],
                        "verdicts": json.dumps(record["verdicts"]),
                        "passed": record["passed"],
                        "issue_count": record["issue_count"],
                        "feedback": json.dumps(record["feedback"]),
                        "reflection": record["reflection"],
                        "tokens_used": record["tokens_used"],
                        "decision": record["decision"],
                    },
                )

    async def audit(self, tenant_id: str, run_id: UUID | None, actor: str, action: str, outcome: str) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("""
                INSERT INTO audit_events (tenant_id, run_id, actor, action, outcome, policy_version)
                VALUES (:t, :r, :a, :act, :o, :p)
            """),
                {
                    "t": tenant_id,
                    "r": run_id,
                    "a": actor,
                    "act": action,
                    "o": outcome,
                    "p": POLICY_VERSION,
                },
            )

    async def get_run(self, tenant_id: str, run_id: UUID) -> dict[str, Any] | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text("SELECT * FROM runs WHERE id = :id AND tenant_id = :t"),
                        {"id": run_id, "t": tenant_id},
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            rounds = (
                (
                    await conn.execute(
                        text("SELECT * FROM rounds WHERE run_id = :id ORDER BY round_no"),
                        {"id": run_id},
                    )
                )
                .mappings()
                .all()
            )
        run = dict(row)
        run["rounds"] = [dict(r) for r in rounds]
        return run

    async def list_runs(self, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        async with self._engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text("SELECT * FROM runs WHERE tenant_id = :t ORDER BY created_at DESC LIMIT :n"),
                        {"t": tenant_id, "n": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(r) for r in rows]

    async def list_audit(self, tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
        async with self._engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text("SELECT * FROM audit_events WHERE tenant_id = :t ORDER BY id DESC LIMIT :n"),
                        {"t": tenant_id, "n": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(r) for r in rows]

    async def metrics_rows(self, tenant_id: str) -> tuple[list[dict], list[dict]]:
        async with self._engine.connect() as conn:
            runs = (
                (
                    await conn.execute(
                        text(
                            "SELECT status, duration_ms, tokens_used, rounds_used FROM runs "
                            "WHERE tenant_id = :t ORDER BY created_at DESC LIMIT 1000"
                        ),
                        {"t": tenant_id},
                    )
                )
                .mappings()
                .all()
            )
            rounds = (
                (
                    await conn.execute(
                        text(
                            "SELECT r.verdicts FROM rounds r JOIN runs u ON u.id = r.run_id "
                            "WHERE u.tenant_id = :t LIMIT 5000"
                        ),
                        {"t": tenant_id},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(r) for r in runs], [dict(r) for r in rounds]

    def is_stale(self, created_or_updated: datetime) -> bool:
        return datetime.now(UTC) - created_or_updated.astimezone(UTC) > self._stale
