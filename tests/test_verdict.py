import copy

import pytest
from pydantic import ValidationError

from services.verdict.engine import (
    DIMENSIONS,
    Engine,
    EngineConfig,
    apply_challenges,
    load_config,
    weight_variants,
)
from shared.contracts import Decision, Dimension, VerdictInput


def revised(value: VerdictInput, **updates: object) -> VerdictInput:
    return VerdictInput.model_validate({**value.model_dump(), **updates})


def with_scores(value: VerdictInput, numbers: list[float | None], confidence: float = 0.8) -> VerdictInput:
    scores = []
    for original, number in zip(value.scores, numbers, strict=True):
        item = original.model_dump()
        item.update(
            score=number,
            confidence=confidence if number is not None else 0,
            evidence_ids=item["evidence_ids"] if number is not None else [],
        )
        scores.append(item)
    return revised(value, scores=scores)


def test_brief_worked_example_and_weight_flip(example: VerdictInput) -> None:
    result = Engine().evaluate(example)
    assert result.verdict == Decision.GO
    assert result.score == 70.5
    assert result.stability == "BORDERLINE"
    assert len(result.sensitivity) == 14
    flip = next(c for c in result.sensitivity if c.parameter == "weight.feasibility" and c.delta == -0.2)
    assert flip.score == pytest.approx(69.8666666667)
    assert flip.verdict == Decision.PIVOT
    assert result.synthetic


def test_brief_narrower_competition_example_is_stable(example: VerdictInput) -> None:
    scores = [s.model_dump() for s in example.scores]
    scores[1]["score"] = 3
    result = Engine().evaluate(revised(example, scores=scores))
    assert result.score == 73.5
    assert result.verdict == Decision.GO
    assert result.stability == "STABLE"


@pytest.mark.parametrize("count,platforms", [(0, 0), (2, 2), (3, 1)])
def test_evidence_gate_has_priority(example: VerdictInput, count: int, platforms: int) -> None:
    data = example.model_dump()
    data["evidence"] = data["evidence"][:count]
    for evidence in data["evidence"]:
        if platforms == 1:
            evidence["source"] = "github"
    for score in data["scores"]:
        score.update(score=None, confidence=0, evidence_ids=[])
    data["facts"] = {"estimated_hours": 9999, "legal_safety_blocker": "Unsafe"}
    result = Engine().evaluate(VerdictInput.model_validate(data))
    assert result.verdict == Decision.INSUFFICIENT
    assert result.gates["risk"].status == "not_checked"
    assert result.missing


def test_three_chunks_of_one_source_do_not_pass(example: VerdictInput) -> None:
    data = example.model_dump()
    for evidence in data["evidence"]:
        evidence["independent_source"] = "one-organization"
    assert Engine().evaluate(VerdictInput.model_validate(data)).verdict == Decision.INSUFFICIENT


@pytest.mark.parametrize(
    "hours,decision", [(240, Decision.GO), (240.0001, Decision.NO_GO), (None, Decision.INSUFFICIENT)]
)
def test_feasibility_boundary(example: VerdictInput, hours: float | None, decision: Decision) -> None:
    result = Engine().evaluate(revised(example, facts={"estimated_hours": hours}))
    assert result.verdict == decision
    if decision == Decision.NO_GO:
        assert "gap" in result.explanation


def test_same_idea_different_profile_changes_verdict(example: VerdictInput) -> None:
    data = example.profile.model_dump()
    data.update(hours_per_week=2, weeks_available=10, team_size=1, version=2)
    result = Engine().evaluate(revised(example, profile=data))
    assert result.verdict == Decision.NO_GO
    assert result.versions["profile"] == "2"


def test_named_safety_blocker_overrides_perfect_scores(example: VerdictInput) -> None:
    value = with_scores(example, [5.0] * 6)
    result = Engine().evaluate(
        revised(value, facts={"estimated_hours": 1, "legal_safety_blocker": "Unconsented medical records"})
    )
    assert result.verdict == Decision.NO_GO
    assert "Unconsented" in result.explanation
    assert result.score is None


@pytest.mark.parametrize("difference,decision", [(2.9999, Decision.NO_GO), (3.0, Decision.GO)])
def test_duplicate_exception_edge(example: VerdictInput, difference: float, decision: Decision) -> None:
    value = with_scores(example, [4.0, 4.0, difference, 4.0, 4.0, 4.0])
    result = Engine().evaluate(
        revised(
            value,
            facts={
                "estimated_hours": 100,
                "duplicate_product": "Known clone",
                "duplicate_evidence_ids": ["fixture-0#c0"],
            },
        )
    )
    assert result.verdict == decision
    if decision == Decision.NO_GO:
        assert "Known clone" in result.explanation


@pytest.mark.parametrize(
    "number,decision",
    [(3.5, Decision.GO), (3.499999, Decision.PIVOT), (2.5, Decision.PIVOT), (2.499999, Decision.NO_GO)],
)
def test_weighted_threshold_edges(example: VerdictInput, number: float, decision: Decision) -> None:
    assert Engine().evaluate(with_scores(example, [number] * 6)).verdict == decision


def test_floor_edge_and_learning_exemption(example: VerdictInput) -> None:
    assert Engine().evaluate(with_scores(example, [1.5, 5.0, 5.0, 5.0, 5.0, 5.0])).verdict == Decision.GO
    assert (
        Engine().evaluate(with_scores(example, [1.49999, 5.0, 5.0, 5.0, 5.0, 5.0])).verdict == Decision.PIVOT
    )
    assert Engine().evaluate(with_scores(example, [5.0, 5.0, 5.0, 5.0, 5.0, 0.0])).verdict == Decision.GO


def test_confidence_formula_and_abstention(example: VerdictInput) -> None:
    low = with_scores(example, [4.0] * 6, confidence=0.1)
    assert Engine().evaluate(low).confidence == pytest.approx(0.37)
    assert Engine().evaluate(low).verdict == Decision.INSUFFICIENT
    boundary = with_scores(example, [4.0] * 6, confidence=2 / 7)
    assert Engine().evaluate(boundary).confidence == pytest.approx(0.5)
    assert Engine().evaluate(boundary).verdict == Decision.GO


def test_missing_dimension_and_unknown_ids_abstain_or_reject(example: VerdictInput) -> None:
    missing = Engine().evaluate(revised(example, scores=example.scores[:5]))
    assert missing.verdict == Decision.INSUFFICIENT
    assert "learning" in missing.missing
    with pytest.raises(ValidationError, match="Unknown evidence"):
        data = example.model_dump()
        data["scores"][0]["evidence_ids"] = ["fabricated"]
        VerdictInput.model_validate(data)
    assert (
        Engine().evaluate(with_scores(example, [None, 4.0, 4.0, 4.0, 4.0, 4.0])).verdict
        == Decision.INSUFFICIENT
    )


def test_weight_perturbations_remain_normalized(example: VerdictInput) -> None:
    original = load_config().weights[example.profile.goal]
    for parameter, delta, weights in weight_variants(original):
        dimension = Dimension(parameter.split(".")[1])
        assert weights[dimension] == pytest.approx(original[dimension] * (1 + delta))
        assert sum(weights.values()) == pytest.approx(100)
        assert all(weight >= 0 for weight in weights.values())


def test_sensitivity_uses_least_confident_not_weakest(example: VerdictInput) -> None:
    data = example.model_dump()
    data["scores"][5]["confidence"] = 0.55
    result = Engine().evaluate(VerdictInput.model_validate(data))
    assert {case.parameter for case in result.sensitivity if case.parameter.startswith("score.")} == {
        "score.learning"
    }


def test_challenge_dedup_cap_and_unsupported_noop(example: VerdictInput) -> None:
    objection = {"id": "a", "dimension": "competition", "supported": True, "evidence_ids": ["fixture-0#c0"]}
    once = apply_challenges(example, [objection, objection])
    assert once.scores[1].score == 1.5
    assert once.scores[1].confidence == pytest.approx(0.5)
    many = [{**objection, "id": str(n)} for n in range(3)]
    capped = apply_challenges(example, many)
    assert capped.scores[1].score == 1
    assert capped.scores[1].confidence == pytest.approx(0.3)
    assert apply_challenges(example, [{**objection, "supported": False}]) == example
    with pytest.raises(ValueError, match="real evidence"):
        apply_challenges(example, [{**objection, "evidence_ids": ["fake"]}])


def test_whatif_is_minimal_and_does_not_mutate_input(example: VerdictInput) -> None:
    value = with_scores(example, [3.0] * 6)
    before = copy.deepcopy(value.model_dump())
    result = Engine().evaluate(value)
    proposal = result.what_would_make_go[0]
    # Need 10 total points; highest-weight feasibility costs 2.5 points per score point.
    assert proposal["dimension_targets"] == {"feasibility": 5.0}
    assert proposal["total_score_improvement"] == pytest.approx(2)
    assert proposal["new_score"] == pytest.approx(70)
    assert proposal["requires_new_evidence"]
    assert value.model_dump() == before


def test_borderline_whatif_is_stable_when_hypothetically_rescored(example: VerdictInput) -> None:
    proposal = Engine().evaluate(example).what_would_make_go[0]
    targets = proposal["dimension_targets"]
    data = example.model_dump()
    for score in data["scores"]:
        score["score"] = targets.get(score["dimension"], score["score"])
    data["version"] = 2
    result = Engine().evaluate(VerdictInput.model_validate(data))
    assert result.verdict == Decision.GO and result.stability == "STABLE"
    assert result.version == 2


def test_determinism_and_config_validation(example: VerdictInput) -> None:
    assert Engine().evaluate(example) == Engine().evaluate(example)
    data = load_config().model_dump()
    data["weights"]["portfolio"]["risk"] = 11
    with pytest.raises(ValidationError, match="sum to 100"):
        EngineConfig.model_validate(data)
    data = load_config().model_dump()
    data["thresholds"]["T_no"] = 80
    with pytest.raises(ValidationError, match="cannot exceed"):
        EngineConfig.model_validate(data)
    assert len(DIMENSIONS) == 6


def test_stable_whatif_handles_clipped_learning_score(example: VerdictInput) -> None:
    value = with_scores(example, [4.25] * 5 + [0.5])
    data = value.model_dump()
    data["scores"][5]["confidence"] = 0.1
    value = VerdictInput.model_validate(data)
    result = Engine().evaluate(value)
    assert result.verdict == Decision.GO and result.stability == "BORDERLINE"
    targets = result.what_would_make_go[0]["dimension_targets"]
    updated = {s.dimension: targets.get(s.dimension, s.score) for s in value.scores}
    assert all(c.verdict == Decision.GO for c in Engine().sensitivity(value, updated, result.weights))


def test_sensitivity_rechecks_duplicate_gate(example: VerdictInput) -> None:
    value = with_scores(example, [4.0, 4.0, 3.0, 4.0, 4.0, 4.0])
    data = value.model_dump()
    data["scores"][2]["confidence"] = 0.1
    data["facts"].update(duplicate_product="Known product", duplicate_evidence_ids=["fixture-0#c0"])
    result = Engine().evaluate(VerdictInput.model_validate(data))
    case = next(c for c in result.sensitivity if c.parameter == "score.differentiation" and c.delta == -1)
    assert result.verdict == Decision.GO
    assert case.verdict == Decision.NO_GO
