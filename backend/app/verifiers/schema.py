"""Deterministic schema verifier: the model output must be a valid Draft (p07 draft/v1)."""

from pydantic import ValidationError

from ..contracts import Draft, Issue, Verdict
from .base import VerifyContext


class SchemaVerifier:
    name = "schema"
    kind = "deterministic"
    description = "Model output must parse as a Draft: answer plus claims, no extra keys."

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft_raw is None:
            return Verdict(
                verifier=self.name,
                kind=self.kind,
                passed=False,
                score=0.0,
                issues=[Issue(code="schema_invalid", message="No draft was produced")],
            )
        try:
            Draft.model_validate(ctx.draft_raw)
        except ValidationError as exc:
            # Field paths only. Values are never echoed back into feedback or telemetry.
            fields = sorted({".".join(str(p) for p in err["loc"]) or "root" for err in exc.errors()})
            return Verdict(
                verifier=self.name,
                kind=self.kind,
                passed=False,
                score=0.0,
                issues=[Issue(code="schema_invalid", message=f"Invalid fields: {', '.join(fields)[:200]}")],
            )
        return Verdict(verifier=self.name, kind=self.kind, passed=True, score=1.0)
