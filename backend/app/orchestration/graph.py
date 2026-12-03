"""LangGraph generate -> verify -> decide -> reflect loop.

The graph owns state transitions. Model calls use per-call deadlines and bounded retries with
backoff; the whole run is bounded by timeout_seconds and token_budget (see stop_rules.py).
Dependencies (adapter, verifiers, settings) are injected so tests can drive every branch.
"""

import asyncio
import time
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import Settings
from ..contracts import Draft, EvidenceItem, Issue, RoundRecord, Verdict
from ..errors import normalise_exception
from ..telemetry import tracer
from ..verifiers import VerifyContext
from .feedback import feedback_for, reflection_text
from .stop_rules import STOP_TO_STATUS, decide


@dataclass
class RunInput:
    task: str
    evidence: list[EvidenceItem]
    quarantined: set[str]
    max_rounds: int
    timeout_seconds: float
    token_budget: int
    max_retries: int
    scenario: str


class RunState(TypedDict, total=False):
    round_no: int
    feedback: list[str]
    previous_issue_count: int | None
    tokens_used: int
    attempts_made: int
    draft_raw: dict[str, Any] | None
    draft: Any
    verdicts: list[Verdict]
    issue_count: int
    all_passed: bool
    decision: str
    stop_reason: str | None
    rounds: list[dict[str, Any]]
    terminal: dict[str, Any] | None
    status: str
    final_answer: str | None
    final_citations: list[str]
    started: float


def _elapsed(started: float) -> float:
    return time.monotonic() - started


def build_graph(*, adapter, verifiers: list, settings: Settings, run: RunInput):
    started = time.monotonic()

    async def generate(state: RunState) -> RunState:
        with tracer.start_as_current_span("p07.generate"):
            round_no = state.get("round_no", 0) + 1
            attempts = 0
            last_error = None
            while attempts <= run.max_retries:
                remaining = run.timeout_seconds - _elapsed(started)
                if remaining <= 0:
                    return {
                        "round_no": round_no,
                        "terminal": {
                            "status": "deadline_exceeded",
                            "stop_reason": "deadline_exceeded",
                            "error": None,
                        },
                    }
                attempts += 1
                try:
                    result = await asyncio.wait_for(
                        adapter.generate(
                            run.task,
                            run.evidence,
                            state.get("feedback", []),
                            round_no,
                            run.scenario,
                            attempts,
                        ),
                        timeout=min(remaining, run.timeout_seconds),
                    )
                    return {
                        "round_no": round_no,
                        "draft_raw": result.draft,
                        "tokens_used": state.get("tokens_used", 0) + result.tokens,
                        "attempts_made": state.get("attempts_made", 0) + attempts,
                    }
                except Exception as exc:  # noqa: BLE001 - normalised, then retried or stopped
                    failure = normalise_exception(exc)
                    last_error = failure
                    if _elapsed(started) >= run.timeout_seconds:
                        # The whole-run deadline, not the model, ended this attempt.
                        return {
                            "round_no": round_no,
                            "attempts_made": state.get("attempts_made", 0) + attempts,
                            "terminal": {
                                "status": "deadline_exceeded",
                                "stop_reason": "deadline_exceeded",
                                "error": None,
                            },
                        }
                    if failure.category not in ("dependency_timeout", "dependency_unavailable"):
                        break
                    if attempts <= run.max_retries:
                        delay = min(
                            settings.backoff_cap_seconds,
                            settings.backoff_base_seconds * (2 ** (attempts - 1)),
                        )
                        await asyncio.sleep(delay)
            # Every attempt timed out or failed: the remote outcome is unknown, never assumed safe.
            return {
                "round_no": round_no,
                "attempts_made": state.get("attempts_made", 0) + attempts,
                "terminal": {
                    "status": "unknown_outcome",
                    "stop_reason": "generator_unavailable",
                    "error": {
                        "category": "dependency_timeout",
                        "code": last_error.code if last_error else "MODEL_TIMEOUT",
                        "message": last_error.message if last_error else "Model call timed out",
                    },
                },
            }

    async def verify(state: RunState) -> RunState:
        with tracer.start_as_current_span("p07.verify"):
            draft_raw = state.get("draft_raw")
            draft = None
            if draft_raw is not None:
                try:
                    draft = Draft.model_validate(draft_raw)
                except Exception:  # noqa: BLE001 - schema verifier reports the field paths
                    draft = None
            ctx = VerifyContext(
                task=run.task,
                evidence=run.evidence,
                quarantined=run.quarantined,
                draft_raw=draft_raw,
                draft=draft,
            )
            verdicts: list[Verdict] = []
            for verifier in verifiers:
                try:
                    verdicts.append(await verifier.check(ctx))
                except Exception:  # noqa: BLE001 - fail closed with a fixed code
                    verdicts.append(
                        Verdict(
                            verifier=verifier.name,
                            kind=verifier.kind,
                            passed=False,
                            score=0.0,
                            issues=[Issue(code="verifier_error", message="Verifier failed closed")],
                        )
                    )
            tokens = state.get("tokens_used", 0) + int(ctx.extra.get("critique_tokens", 0))
            issue_count = sum(len(v.issues) for v in verdicts)
            return {
                "draft": draft,
                "verdicts": verdicts,
                "issue_count": issue_count,
                "all_passed": all(v.passed for v in verdicts),
                "tokens_used": tokens,
            }

    async def decide_node(state: RunState) -> RunState:
        with tracer.start_as_current_span("p07.decide"):
            decision = decide(
                all_passed=state["all_passed"],
                round_no=state["round_no"],
                max_rounds=run.max_rounds,
                issue_count=state["issue_count"],
                previous_issue_count=state.get("previous_issue_count"),
                tokens_used=state.get("tokens_used", 0),
                token_budget=run.token_budget,
                elapsed_seconds=_elapsed(started),
                timeout_seconds=run.timeout_seconds,
            )
            return {"decision": decision.action, "stop_reason": decision.stop_reason}

    async def reflect(state: RunState) -> RunState:
        with tracer.start_as_current_span("p07.reflect"):
            failing = [v.verifier for v in state["verdicts"] if not v.passed]
            codes = [i.code for v in state["verdicts"] for i in v.issues]
            feedback = feedback_for(codes) if state["decision"] == "reflect" else []
            record = RoundRecord(
                round_no=state["round_no"],
                draft=state["draft_raw"],
                draft_valid=state["draft"] is not None,
                verdicts=state["verdicts"],
                passed=state["all_passed"],
                issue_count=state["issue_count"],
                feedback=feedback,
                reflection=reflection_text(state["round_no"], failing, state["issue_count"]),
                tokens_used=state.get("tokens_used", 0),
                decision=state.get("stop_reason") or "reflect",
            )
            rounds = [*state.get("rounds", []), record.model_dump(mode="json")]
            return {
                "feedback": feedback,
                "rounds": rounds,
                "previous_issue_count": state["issue_count"],
            }

    async def finish(state: RunState) -> RunState:
        terminal = state.get("terminal")
        if terminal:
            return {
                "status": terminal["status"],
                "stop_reason": terminal["stop_reason"],
                "terminal": terminal,
            }
        status = STOP_TO_STATUS[state["stop_reason"]]
        draft: Draft | None = state.get("draft")
        accepted = status == "accepted" and draft is not None
        citations = sorted({c for cl in draft.claims for c in cl.citations}) if draft else []
        return {
            "status": status,
            "final_answer": draft.answer if accepted else None,
            "final_citations": citations if accepted else [],
        }

    def after_generate(state: RunState) -> str:
        return "finish" if state.get("terminal") else "verify"

    def after_reflect(state: RunState) -> str:
        return "generate" if state["decision"] == "reflect" else "finish"

    graph = StateGraph(RunState)
    graph.add_node("generate", generate)
    graph.add_node("verify", verify)
    graph.add_node("decide", decide_node)
    graph.add_node("reflect", reflect)
    graph.add_node("finish", finish)
    graph.add_edge(START, "generate")
    graph.add_conditional_edges("generate", after_generate, {"verify": "verify", "finish": "finish"})
    graph.add_edge("verify", "decide")
    graph.add_edge("decide", "reflect")
    graph.add_conditional_edges("reflect", after_reflect, {"generate": "generate", "finish": "finish"})
    graph.add_edge("finish", END)
    return graph.compile(), started
