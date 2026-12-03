import pytest
from pydantic import ValidationError

from app.contracts import Draft, EvidenceItem, RunRequest, Verdict
from app.errors import ModelFailure, normalise_exception

from .helpers import run_body


def test_valid_run_request_is_accepted():
    request = RunRequest.model_validate(run_body())
    assert request.max_rounds == 3 and len(request.evidence) == 2


@pytest.mark.parametrize("bad_id", ["EV-1", "-ev", "ev 1", "x" * 40, ""])
def test_evidence_id_pattern_rejects_bad_ids(bad_id):
    with pytest.raises(ValidationError):
        EvidenceItem(id=bad_id, source="s", text="t")


def test_evidence_text_rejects_control_characters():
    with pytest.raises(ValidationError):
        EvidenceItem(id="ev-1", source="s", text="hello\x07world")


@pytest.mark.parametrize("rounds,ok", [(0, False), (1, True), (5, True), (6, False)])
def test_max_rounds_boundaries(rounds, ok):
    if ok:
        RunRequest.model_validate(run_body(max_rounds=rounds))
    else:
        with pytest.raises(ValidationError):
            RunRequest.model_validate(run_body(max_rounds=rounds))


@pytest.mark.parametrize("budget,ok", [(255, False), (256, True), (16384, True), (16385, False)])
def test_token_budget_boundaries(budget, ok):
    if ok:
        RunRequest.model_validate(run_body(token_budget=budget))
    else:
        with pytest.raises(ValidationError):
            RunRequest.model_validate(run_body(token_budget=budget))


def test_duplicate_evidence_ids_are_rejected():
    body = run_body()
    body["evidence"][1]["id"] = body["evidence"][0]["id"]
    with pytest.raises(ValidationError, match="unique"):
        RunRequest.model_validate(body)


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        RunRequest.model_validate(run_body(admin=True))


def test_draft_rejects_extra_keys_and_empty_claims():
    with pytest.raises(ValidationError):
        Draft.model_validate({"answer": "a", "claims": [{"text": "b"}], "role": "admin"})
    with pytest.raises(ValidationError):
        Draft.model_validate({"answer": "a", "claims": []})


def test_verdict_score_must_be_unit_interval():
    with pytest.raises(ValidationError):
        Verdict(verifier="x", kind="deterministic", passed=True, score=1.5)


def test_unknown_exception_is_normalised_without_detail():
    failure = normalise_exception(RuntimeError("secret://internal/details"))
    assert failure.category == "internal"
    assert "secret" not in failure.message


def test_timeout_is_normalised_to_dependency_timeout():
    failure = normalise_exception(TimeoutError("raw sdk text"))
    assert failure.category == "dependency_timeout"
    assert failure.code == "MODEL_TIMEOUT"


def test_model_failure_passes_through_unchanged():
    original = ModelFailure("rate_limit", "X", "fixed")
    assert normalise_exception(original) is original
