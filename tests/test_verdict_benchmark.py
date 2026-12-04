from pathlib import Path

from jobs.verdict_benchmark import evaluate_case
from jobs.verdict_review import read
from shared.scoring import ScoreReply, abstain


def test_failed_evidence_gate_prevents_model_call():
    class Forbidden:
        def score(self, request):
            raise AssertionError("Model must not run before hard gates")

    case = read(Path("eval/scoring/verdict-review-cases.jsonl"))[0]
    result = evaluate_case(case, Forbidden(), "transport-fixture")
    assert result["model_called"] is False
    assert result["verdict"]["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert result["observations"] == []


def test_over_capacity_preserves_official_gate_order_without_calling_model():
    class Forbidden:
        def score(self, request):
            raise AssertionError("Over-capacity case must not call model")

    case = read(Path("eval/scoring/verdict-review-cases.jsonl"))[2]
    result = evaluate_case(case, Forbidden(), "transport-fixture")
    assert result["model_called"] is False
    assert result["verdict"]["verdict"] == "NO-GO"
    assert result["verdict"]["gates"]["feasibility"]["status"] == "fail"


def test_actual_requests_exclude_review_labels_and_keep_unknown_cost():
    class Recorded:
        def __init__(self):
            self.requests = []

        def score(self, request):
            self.requests.append(request.model_dump(mode="json"))
            return ScoreReply(scores=abstain(request, "Explicit transport fixture"), attempts=1)

    case = read(Path("eval/scoring/verdict-review-cases.jsonl"))[1]
    case.aoun_reason = case.nofal_reason = case.reconciliation = "SECRET HUMAN REVIEW LABEL"
    case.aoun = case.nofal = case.reconciled = "GO"
    scorer = Recorded()
    result = evaluate_case(case, scorer, "transport-fixture")
    assert len(scorer.requests) == 4
    assert all(set(r) == {"role", "idea", "profile", "evidence", "features"} for r in scorer.requests)
    assert "SECRET HUMAN REVIEW LABEL" not in str(scorer.requests)
    assert result["cost_usd"] is None and result["cost_measured"] is False
    assert result["verdict"]["verdict"] == "INSUFFICIENT_EVIDENCE"
