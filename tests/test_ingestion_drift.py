"""Synthetic drift fixtures are not operational evidence."""

from datetime import UTC, datetime, timedelta

import pytest

from jobs.ingestion_drift import DriftPolicy, compare
from shared.contracts import IdeaCard

NOW = datetime(2026, 12, 3, tzinfo=UTC)


def card(identifier="one", source="github", tags=None, age=0):
    return IdeaCard(
        id=identifier,
        name="Fixture",
        summary="Fixture description",
        problem="Known problem",
        customer="Students",
        niche_tags=tags or ["developer tools"],
        source=source,
        url="https://example.org/fixture",
        fetched_at=NOW - timedelta(days=age),
        independent_source="fixture",
        text="Fixture source excerpt",
    )


def test_refresh_is_not_a_content_change_and_order_does_not_create_drift():
    old = [card("one", age=2), card("two", source="hackernews")]
    new = [old[1], card("one")]
    result = compare(old, new, NOW)
    assert result["pass"]
    assert result["changes"] == {"added_ids": [], "removed_ids": [], "content_changed_ids": []}
    assert result["observed"]["source_total_variation"] == 0
    assert result["baseline"]["unknown_published_at"] == 2


def test_source_loss_new_niche_and_content_changes_are_visible():
    old = [card("one"), card("two", source="hackernews")]
    changed = card("one").model_copy(update={"summary": "Changed source text"})
    result = compare(old, [changed, card("three", tags=["health"])], NOW)
    assert result["changes"] == {
        "added_ids": ["three"],
        "removed_ids": ["two"],
        "content_changed_ids": ["one"],
    }
    assert result["observed"]["source_total_variation"] == 0.5
    assert result["observed"]["niche_total_variation"] == 0.5
    assert set(result["alerts"]) == {"source_total_variation", "niche_total_variation", "removed_card_share"}


def test_stale_fetch_regression_and_empty_candidate_do_not_look_healthy():
    result = compare([card()], [card(age=30)], NOW)
    assert "stale_share_increase" in result["alerts"]
    empty = compare([card()], [], NOW)
    assert "empty_candidate" in empty["alerts"]
    assert empty["candidate"]["stale_fetch_share"] is None


@pytest.mark.parametrize("invalid", ["duplicate", "synthetic", "future", "naive", "empty_baseline"])
def test_invalid_inputs_are_rejected(invalid):
    baseline = [card()]
    candidate = [card()]
    if invalid == "duplicate":
        candidate *= 2
    elif invalid == "synthetic":
        candidate[0] = candidate[0].model_copy(update={"synthetic": True})
    elif invalid == "future":
        candidate[0] = candidate[0].model_copy(update={"fetched_at": NOW + timedelta(seconds=1)})
    elif invalid == "naive":
        candidate[0] = candidate[0].model_copy(update={"fetched_at": NOW.replace(tzinfo=None)})
    else:
        baseline = []
    with pytest.raises(ValueError):
        compare(baseline, candidate, NOW)


def test_multiple_tags_keep_one_total_weight_per_card_and_threshold_is_strict():
    result = compare(
        [card(tags=["a", "b", "a"])], [card(tags=["a"])], NOW, DriftPolicy(niche_total_variation=0.5)
    )
    assert result["baseline"]["niche_distribution"] == {"a": 0.5, "b": 0.5}
    assert result["observed"]["niche_total_variation"] == 0.5
    assert result["pass"]


def test_verdict_shift_uses_same_cases_and_captures_cancelling_flips():
    from jobs.ingestion_drift import verdict_shift

    result = verdict_shift({"a": "GO", "b": "NO-GO"}, {"a": "NO-GO", "b": "GO"}, DriftPolicy())
    assert result["total_variation"] == 0
    assert result["changed_case_ids"] == ["a", "b"]
    assert not result["alert"]
    shifted = verdict_shift({"a": "GO"}, {"a": "INSUFFICIENT_EVIDENCE"}, DriftPolicy())
    assert shifted["alert"] and shifted["total_variation"] == 1
    with pytest.raises(ValueError, match="same nonempty"):
        verdict_shift({"a": "GO"}, {"b": "GO"}, DriftPolicy())
    with pytest.raises(ValueError):
        verdict_shift({"a": "GO"}, {"a": "unregistered"}, DriftPolicy())
