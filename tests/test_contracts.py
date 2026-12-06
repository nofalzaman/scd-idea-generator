from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from shared.contracts import Decision, DimensionScore, ProfileInput, RunEvent


def test_profile_capacity_is_person_hours() -> None:
    profile = ProfileInput(
        skills=["python"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=[],
    )
    assert profile.available_hours == 240


@pytest.mark.parametrize(
    "score,confidence,evidence",
    [(3, 0.8, []), (None, 0.8, []), (6, 0.8, ["x"]), (float("nan"), 0.8, ["x"]), (3, 0.8, ["x", "x"])],
)
def test_invalid_scores_are_rejected(score: float | None, confidence: float, evidence: list[str]) -> None:
    with pytest.raises(ValidationError):
        DimensionScore(
            dimension="demand_pain",
            score=score,
            confidence=confidence,
            evidence_ids=evidence,
            reason="Test evidence",
            rubric_version="v1",
            model="fixture",
        )


def test_abstention_round_trip() -> None:
    score = DimensionScore(
        dimension="risk",
        score=None,
        confidence=0,
        evidence_ids=[],
        reason="Missing evidence",
        rubric_version="risk@v1",
        model="fixture",
    )
    assert DimensionScore.model_validate_json(score.model_dump_json()) == score


def test_borderline_is_not_a_fifth_verdict() -> None:
    assert len(Decision) == 4
    with pytest.raises(ValueError):
        Decision("BORDERLINE")


def test_event_timestamp_round_trip() -> None:
    event = RunEvent(
        run_id="r1", sequence=1, kind="state", agent="orchestrator", message="Started", ts=datetime.now(UTC)
    )
    assert RunEvent.model_validate_json(event.model_dump_json()) == event
