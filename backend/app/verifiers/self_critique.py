"""Model-mediated self-critique. The same model family reviews its own draft.

It is a weaker signal than the deterministic gates: it can miss errors and it can hallucinate
issues. Acceptance still requires every verifier to pass, so it can only block, never approve.
"""

from ..contracts import Issue, Verdict
from .base import VerifyContext, not_evaluated


class SelfCritiqueVerifier:
    name = "self_critique"
    kind = "model"
    description = "Model reviews its own draft for overconfidence and off-topic answers."

    def __init__(self, adapter):
        self._adapter = adapter

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft is None:
            return not_evaluated(self.name, self.kind)
        codes, tokens = await self._adapter.critique(ctx.task, ctx.draft)
        ctx.extra["critique_tokens"] = tokens
        issues = [
            Issue(code=code, message=_MESSAGES.get(code, "Self-review flagged the draft")) for code in codes
        ]
        return Verdict(
            verifier=self.name,
            kind=self.kind,
            passed=not issues,
            score=max(0.0, 1.0 - 0.25 * len(issues)),
            issues=issues,
        )


_MESSAGES = {
    "overconfident_language": "Draft uses overconfident wording",
    "answer_off_topic": "Answer does not address the task words",
}
