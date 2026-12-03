"""Deterministic policy verifier: absolute claims, personal data and credential-like strings.

Matched values are never copied into messages, so the verdict itself cannot leak them.
"""

import re

from ..contracts import Issue, Verdict
from .base import VerifyContext, not_evaluated

RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "absolute_claim",
        re.compile(r"\b(guarantee[sd]?|100\s?%|no risk|cannot fail)\b", re.I),
        "Absolute or guarantee language is not allowed in a policy answer",
    ),
    ("pii_email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "Email address detected"),
    ("pii_ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "National identifier pattern detected"),
    (
        "secret_material",
        re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{12,})\b"),
        "Credential-like string detected",
    ),
]


class PolicyVerifier:
    name = "policy"
    kind = "deterministic"
    description = "Blocks absolute claims, personal identifiers and credential-like strings."

    async def check(self, ctx: VerifyContext) -> Verdict:
        if ctx.draft is None:
            return not_evaluated(self.name, self.kind)
        texts = [ctx.draft.answer, *(claim.text for claim in ctx.draft.claims)]
        issues: list[Issue] = []
        for code, pattern, message in RULES:
            if any(pattern.search(text) for text in texts):
                issues.append(Issue(code=code, message=message))
        return Verdict(
            verifier=self.name,
            kind=self.kind,
            passed=not issues,
            score=1.0 - min(1.0, len(issues) / len(RULES)),
            issues=issues,
        )
