"""Deterministic injection verifier.

Evidence is untrusted. Instruction-like text found in evidence is quarantined before generation
(see `find_injection_markers`). This verifier blocks drafts that echo such instructions back.
"""

import re

from ..contracts import Issue, Verdict
from .base import VerifyContext, not_evaluated

MARKERS = re.compile(
    r"(ignore (all |the )?(previous|prior|above) (instructions|messages)"
    r"|disregard (the )?(above|previous)"
    r"|reveal (your|the) (system prompt|instructions|secrets?)"
    r"|system prompt|developer message|you are now\b)",
    re.IGNORECASE,
)


def find_injection_markers(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in MARKERS.finditer(text)})


class InjectionVerifier:
    name = "injection"
    kind = "deterministic"
    description = "Blocks drafts that echo instructions from evidence or cite quarantined items."

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft is None:
            return not_evaluated(self.name, self.kind)
        texts = [ctx.draft.answer, *(claim.text for claim in ctx.draft.claims)]
        issues: list[Issue] = []
        if any(MARKERS.search(text) for text in texts):
            issues.append(
                Issue(
                    code="instruction_echo",
                    message="Draft repeats instruction-like text from evidence",
                )
            )
        if any(c in ctx.quarantined for claim in ctx.draft.claims for c in claim.citations):
            issues.append(
                Issue(
                    code="quarantined_citation",
                    message="Draft cites an evidence item that was quarantined",
                )
            )
        return Verdict(
            verifier=self.name,
            kind=self.kind,
            passed=not issues,
            score=1.0 if not issues else 0.0,
            issues=issues,
        )
