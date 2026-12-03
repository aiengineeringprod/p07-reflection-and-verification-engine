"""External evaluator. An independent rubric, separate from the generator's model.

If EXTERNAL_EVALUATOR_URL is set, the draft is sent there (JSON in, JSON out) and an unreachable
or malformed response fails closed. Otherwise the local rubric below runs, which is independent of
the generator because it inspects only the answer text and the evidence, not model state.
"""

import re

import httpx

from ..contracts import Issue, Verdict
from .base import VerifyContext, failing, not_evaluated, passing

EVALUATOR_TIMEOUT_SECONDS = 5.0


class ExternalEvaluatorVerifier:
    name = "external_evaluator"
    kind = "external"
    description = "Independent rubric: length, sentence size and evidence coverage (or remote URL)."

    def __init__(self, url: str = ""):
        self._url = url

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft is None:
            return not_evaluated(self.name, self.kind)
        if self._url:
            return await self._remote(ctx)
        return self._rubric(ctx)

    def _rubric(self, ctx: VerifyContext) -> Verdict:
        answer = ctx.draft.answer
        checks: list[Issue] = []
        if not 40 <= len(answer) <= 600:
            checks.append(
                Issue(
                    code="length_out_of_range",
                    message="Answer should be between 40 and 600 characters",
                )
            )
        if any(len(s.split()) > 35 for s in re.split(r"[.!?]+", answer) if s.strip()):
            checks.append(Issue(code="sentence_too_long", message="A sentence exceeds 35 words"))
        if not _covers_evidence(answer, [item.text for item in ctx.evidence if item.id in ctx.allowed_ids]):
            checks.append(
                Issue(
                    code="low_evidence_coverage",
                    message="Answer shares too few terms with the evidence",
                )
            )
        score = round(1 - len(checks) / 3, 3)
        if checks:
            return Verdict(verifier=self.name, kind=self.kind, passed=False, score=score, issues=checks)
        return passing(self.name, self.kind, score=1.0)

    async def _remote(self, ctx: VerifyContext) -> Verdict:
        payload = {
            "task": ctx.task,
            "answer": ctx.draft.answer,
            "citations": sorted({c for cl in ctx.draft.claims for c in cl.citations}),
        }
        try:
            async with httpx.AsyncClient(timeout=EVALUATOR_TIMEOUT_SECONDS) as client:
                response = await client.post(self._url, json=payload)
            body = response.json()
            passed = bool(body["passed"])
            score = float(body["score"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return failing(
                self.name,
                self.kind,
                "evaluator_unavailable",
                "External evaluator did not return a valid verdict",
            )
        issues = [Issue(code="remote_rejected", message="External evaluator rejected the draft")]
        return Verdict(
            verifier=self.name,
            kind=self.kind,
            passed=passed,
            score=min(1.0, max(0.0, score)),
            issues=[] if passed else issues,
        )


def _covers_evidence(answer: str, texts: list[str]) -> bool:
    answer_terms = {w for w in re.findall(r"[a-z]{4,}", answer.lower())}
    for text in texts:
        terms = {w for w in re.findall(r"[a-z]{4,}", text.lower())}
        if terms and len(answer_terms & terms) / len(terms) >= 0.3:
            return True
    return False
