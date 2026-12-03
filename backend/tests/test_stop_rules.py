from app.orchestration.feedback import feedback_for, reflection_text
from app.orchestration.stop_rules import STOP_TO_STATUS, decide

BASE = dict(
    all_passed=False,
    round_no=1,
    max_rounds=3,
    issue_count=3,
    previous_issue_count=None,
    tokens_used=100,
    token_budget=4096,
    elapsed_seconds=1.0,
    timeout_seconds=20.0,
)


def d(**changes):
    return decide(**{**BASE, **changes})


def test_all_passed_accepts_even_at_the_last_round():
    assert d(all_passed=True, round_no=3, issue_count=0).action == "accept"


def test_first_failing_round_reflects():
    decision = d()
    assert (decision.action, decision.stop_reason) == ("reflect", None)


def test_deadline_boundary_stops_when_elapsed_equals_timeout():
    assert d(elapsed_seconds=20.0).stop_reason == "deadline_exceeded"
    assert d(elapsed_seconds=19.999).action == "reflect"


def test_token_budget_boundary_stops_when_spent_equals_budget():
    assert d(tokens_used=4096).stop_reason == "token_budget_exhausted"
    assert d(tokens_used=4095).action == "reflect"


def test_round_limit_boundary_escalates_on_last_round():
    assert d(round_no=3).stop_reason == "max_rounds_reached"
    assert d(round_no=2).action == "reflect"


def test_no_progress_stops_when_issue_count_does_not_drop():
    assert d(issue_count=3, previous_issue_count=3).stop_reason == "no_progress"
    assert d(issue_count=3, previous_issue_count=4).action == "reflect"


def test_deadline_outranks_budget_and_round_limit():
    decision = d(elapsed_seconds=25, tokens_used=9999, round_no=9)
    assert decision.stop_reason == "deadline_exceeded"


def test_every_stop_reason_maps_to_a_terminal_status():
    assert STOP_TO_STATUS == {
        "all_verifiers_passed": "accepted",
        "max_rounds_reached": "escalated",
        "no_progress": "stopped_no_progress",
        "token_budget_exhausted": "budget_exhausted",
        "deadline_exceeded": "deadline_exceeded",
    }


def test_feedback_dedupes_and_has_a_fallback_for_unknown_codes():
    items = feedback_for(["uncited_claim", "uncited_claim", "mystery_code"])
    assert len(items) == 2 and items[1].startswith("Revise the draft")


def test_feedback_never_contains_matched_content():
    assert all("@" not in text for text in feedback_for(["pii_email"]))


def test_reflection_text_for_passing_and_failing_rounds():
    assert "every verifier passed" in reflection_text(2, [], 0)
    assert "2 blocking issue(s)" in reflection_text(1, ["citation", "policy"], 2)
