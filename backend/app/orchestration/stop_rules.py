"""Pure stopping rules. No I/O, so every branch is unit-testable.

Order matters and is documented in docs/architecture.md:
1. all verifiers passed            -> accept
2. whole-run deadline reached      -> stop: deadline_exceeded
3. token budget spent              -> stop: token_budget_exhausted
4. round limit reached             -> stop: max_rounds_reached (escalate to a human)
5. blocking issues did not drop    -> stop: no_progress (a revision that does not help is wasted)
6. otherwise                       -> reflect and run another round
"""

from dataclasses import dataclass
from typing import Literal

Action = Literal["accept", "reflect", "stop"]

STOP_TO_STATUS = {
    "all_verifiers_passed": "accepted",
    "max_rounds_reached": "escalated",
    "no_progress": "stopped_no_progress",
    "token_budget_exhausted": "budget_exhausted",
    "deadline_exceeded": "deadline_exceeded",
}


@dataclass(frozen=True)
class Decision:
    action: Action
    stop_reason: str | None


def decide(
    *,
    all_passed: bool,
    round_no: int,
    max_rounds: int,
    issue_count: int,
    previous_issue_count: int | None,
    tokens_used: int,
    token_budget: int,
    elapsed_seconds: float,
    timeout_seconds: float,
) -> Decision:
    if all_passed:
        return Decision("accept", "all_verifiers_passed")
    if elapsed_seconds >= timeout_seconds:
        return Decision("stop", "deadline_exceeded")
    if tokens_used >= token_budget:
        return Decision("stop", "token_budget_exhausted")
    if round_no >= max_rounds:
        return Decision("stop", "max_rounds_reached")
    if previous_issue_count is not None and issue_count >= previous_issue_count:
        return Decision("stop", "no_progress")
    return Decision("reflect", None)
