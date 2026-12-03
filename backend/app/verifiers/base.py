"""Shared verifier types. Every verifier is one file and returns a `Verdict`.

Verifiers never raise into the orchestrator: a crash becomes a failing verdict with a fixed code,
so the run fails closed instead of accepting an unchecked draft.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..contracts import Draft, EvidenceItem, Issue, Verdict


@dataclass
class VerifyContext:
    task: str
    evidence: list[EvidenceItem]
    quarantined: set[str]
    draft_raw: dict[str, Any] | None
    draft: Draft | None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def allowed_ids(self) -> set[str]:
        return {item.id for item in self.evidence if item.id not in self.quarantined}


class Verifier(Protocol):
    name: str
    kind: str
    description: str

    async def check(self, ctx: VerifyContext) -> Verdict: ...


def failing(name: str, kind: str, code: str, message: str) -> Verdict:
    return Verdict(
        verifier=name,
        kind=kind,
        passed=False,
        score=0.0,
        issues=[Issue(code=code, message=message)],
    )


def not_evaluated(name: str, kind: str) -> Verdict:
    return failing(name, kind, "not_evaluated", "Draft did not pass schema validation")


def passing(name: str, kind: str, score: float = 1.0, refs: list[str] | None = None) -> Verdict:
    return Verdict(verifier=name, kind=kind, passed=True, score=score, evidence_refs=refs or [])
