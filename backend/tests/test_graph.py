"""Drives the LangGraph loop end to end (no database). Covers the stopping rules and retry bounds."""

from app.contracts import Issue, Verdict
from app.orchestration.graph import RunInput, build_graph
from app.verifiers import build_verifiers

from .helpers import (
    TASK,
    ScriptedAdapter,
    always_bad_request,
    always_timeout,
    evidence,
    make_settings,
    slow_then_ok,
)

SETTINGS = make_settings()


async def run(
    adapter=None,
    verifiers=None,
    *,
    scenario="none",
    max_rounds=3,
    token_budget=4096,
    timeout_seconds=20.0,
    max_retries=2,
    ev=None,
):
    adapter = adapter or ScriptedAdapter()
    graph, _ = build_graph(
        adapter=adapter,
        verifiers=verifiers if verifiers is not None else build_verifiers(SETTINGS, adapter),
        settings=SETTINGS,
        run=RunInput(
            task=TASK,
            evidence=ev or evidence(),
            quarantined=set(),
            max_rounds=max_rounds,
            timeout_seconds=timeout_seconds,
            token_budget=token_budget,
            max_retries=max_retries,
            scenario=scenario,
        ),
    )
    state = await graph.ainvoke(
        {
            "round_no": 0,
            "feedback": [],
            "previous_issue_count": None,
            "tokens_used": 0,
            "attempts_made": 0,
            "rounds": [],
        },
        {"recursion_limit": 80},
    )
    return state, adapter


async def test_clean_draft_is_accepted_in_one_round():
    state, _ = await run(scenario="none")
    assert state["status"] == "accepted" and len(state["rounds"]) == 1
    assert state["final_citations"] == ["ev-1", "ev-2"]


async def test_revision_fixes_citations_and_absolute_language_in_round_two():
    state, _ = await run(scenario="needs_revision")
    assert state["status"] == "accepted"
    first, second = state["rounds"]
    assert first["passed"] is False and first["decision"] == "reflect"
    assert {"uncited_claim", "absolute_claim"} <= {i["code"] for v in first["verdicts"] for i in v["issues"]}
    assert second["passed"] is True and second["decision"] == "all_verifiers_passed"


async def test_unfixable_draft_stops_on_no_progress_not_at_the_round_limit():
    state, _ = await run(scenario="unfixable", max_rounds=5)
    assert state["status"] == "stopped_no_progress"
    assert len(state["rounds"]) == 2


async def test_round_limit_escalates_when_progress_continues_but_not_done():
    state, _ = await run(scenario="unfixable", max_rounds=1)
    assert state["status"] == "escalated" and state["stop_reason"] == "max_rounds_reached"


async def test_token_budget_stops_the_loop_once_spent():
    state, _ = await run(scenario="unfixable", token_budget=100)
    assert state["status"] == "budget_exhausted"


async def test_deadline_stops_a_slow_generator():
    state, _ = await run(
        adapter=ScriptedAdapter(generate_fn=slow_then_ok), timeout_seconds=0.5, max_retries=0
    )
    assert state["status"] == "deadline_exceeded"


async def test_one_timeout_is_retried_and_the_run_still_succeeds():
    state, adapter = await run(scenario="generator_timeout_once")
    assert state["status"] == "accepted"
    assert adapter.calls == 2 and state["attempts_made"] == 2


async def test_persistent_timeouts_give_unknown_outcome_after_bounded_retries():
    state, adapter = await run(adapter=ScriptedAdapter(generate_fn=always_timeout), max_retries=2)
    assert state["status"] == "unknown_outcome"
    assert adapter.calls == 3
    assert state["terminal"]["error"]["category"] == "dependency_timeout"


async def test_non_retryable_failure_is_not_retried():
    state, adapter = await run(adapter=ScriptedAdapter(generate_fn=always_bad_request), max_retries=3)
    assert state["status"] == "unknown_outcome" and adapter.calls == 1


async def test_crashing_verifier_fails_closed_with_fixed_code():
    class Crasher:
        name = "crasher"
        kind = "deterministic"
        description = "raises"

        async def check(self, ctx):
            raise RuntimeError("internal detail that must not leak")

    state, _ = await run(verifiers=[Crasher()])
    assert state["status"] != "accepted"
    codes = [i["code"] for v in state["rounds"][0]["verdicts"] for i in v["issues"]]
    assert codes == ["verifier_error"]
    assert "internal detail" not in str(state["rounds"][0]["verdicts"])


async def test_every_verifier_runs_each_round_even_after_a_failure():
    state, _ = await run(scenario="needs_revision")
    names = [v["verifier"] for v in state["rounds"][0]["verdicts"]]
    assert names == [
        "schema",
        "citation",
        "policy",
        "injection",
        "self_critique",
        "external_evaluator",
    ]


async def test_self_critique_issues_are_reported_as_blocking_verdict():
    adapter = ScriptedAdapter(critique_issues=["overconfident_language"])
    state, _ = await run(adapter=adapter, scenario="none", max_rounds=2)
    assert state["status"] != "accepted"
    critique = [v for v in state["rounds"][0]["verdicts"] if v["verifier"] == "self_critique"][0]
    assert critique["passed"] is False and critique["kind"] == "model"


def test_verdict_model_accepts_issue_objects():
    assert (
        Verdict(
            verifier="v",
            kind="model",
            passed=False,
            score=0.5,
            issues=[Issue(code="c", message="m")],
        )
        .issues[0]
        .severity
        == "blocking"
    )
