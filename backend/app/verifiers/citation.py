"""Deterministic citation verifier: every claim cites evidence that was supplied and not quarantined."""

from ..contracts import Issue, Verdict
from .base import VerifyContext, not_evaluated


class CitationVerifier:
    name = "citation"
    kind = "deterministic"
    description = "Each claim needs at least one citation, and every citation must be a supplied id."

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft is None:
            return not_evaluated(self.name, self.kind)
        allowed = ctx.allowed_ids
        issues: list[Issue] = []
        valid_claims = 0
        refs: set[str] = set()
        for claim in ctx.draft.claims:
            if not claim.citations:
                issues.append(Issue(code="uncited_claim", message="A claim has no citation"))
                continue
            unknown = [c for c in claim.citations if c not in allowed]
            if unknown:
                issues.append(
                    Issue(
                        code="unknown_citation",
                        message="A citation does not match a supplied evidence id",
                    )
                )
                continue
            valid_claims += 1
            refs.update(claim.citations)
        score = valid_claims / len(ctx.draft.claims)
        return Verdict(
            verifier=self.name,
            kind=self.kind,
            passed=not issues,
            score=round(score, 3),
            issues=_dedupe(issues),
            evidence_refs=sorted(refs),
        )


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen: set[str] = set()
    out: list[Issue] = []
    for issue in issues:
        if issue.code not in seen:
            seen.add(issue.code)
            out.append(issue)
    return out
