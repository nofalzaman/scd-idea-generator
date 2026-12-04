from pathlib import Path

import pytest

from jobs.verdict_review import ReviewCase, combine, context, read, review_summary, validate_frozen


def packet():
    return read(Path("eval/scoring/verdict-review-cases.jsonl"))[:1]


def labelled(original, person, verdict="INSUFFICIENT_EVIDENCE"):
    values = original[0].model_dump()
    values.update(
        {
            person: verdict,
            person + "_reason": "Fixture review: source excerpts do not establish all dimensions.",
        }
    )
    return [ReviewCase.model_validate(values)]


def test_independent_reviews_do_not_auto_reconcile_even_when_agree():
    original = packet()
    result = combine(original, labelled(original, "aoun"), labelled(original, "nofal"))
    assert result[0].reconciled is None
    assert context(result[0]) == context(original[0])


def test_altered_context_and_crossfilled_labels_are_rejected():
    original = packet()
    aoun = labelled(original, "aoun")
    nofal = labelled(original, "nofal")
    aoun[0].profile.hours_per_week = 5
    with pytest.raises(ValueError, match="frozen"):
        combine(original, aoun, nofal)
    aoun = labelled(original, "aoun")
    aoun[0].nofal_reason = "Fixture second reviewer explanation."
    aoun[0].nofal = aoun[0].aoun
    with pytest.raises(ValueError, match="only its own"):
        combine(original, aoun, nofal)


def test_missing_decisions_and_unexplained_reconciliation_fail():
    original = packet()
    with pytest.raises(ValueError, match="Missing human"):
        combine(original, original, labelled(original, "nofal"))
    values = labelled(original, "aoun")[0].model_dump()
    values.update(
        nofal="INSUFFICIENT_EVIDENCE",
        nofal_reason="Fixture independent review reason.",
        reconciled="INSUFFICIENT_EVIDENCE",
    )
    with pytest.raises(ValueError, match="explicit reason"):
        ReviewCase.model_validate(values)


def test_final_validation_rechecks_frozen_context_after_reconciliation():
    original = packet()
    reviewed = combine(original, labelled(original, "aoun"), labelled(original, "nofal"))
    reviewed[0] = ReviewCase.model_validate(
        {
            **reviewed[0].model_dump(),
            "reconciled": "INSUFFICIENT_EVIDENCE",
            "reconciliation": "Fixture reviewers agreed that supporting evidence is missing.",
        }
    )
    validate_frozen(original, reviewed)
    reviewed[0].facts.estimated_hours = 999
    with pytest.raises(ValueError, match="frozen"):
        validate_frozen(original, reviewed)


def test_final_validation_rejects_missing_duplicate_and_unknown_cases():
    original = read(Path("eval/scoring/verdict-review-cases.jsonl"))[:2]
    for reviewed in [
        [],
        original[:1],
        [original[0], original[0]],
        [original[0], original[1].model_copy(update={"idea_id": "unknown"})],
    ]:
        with pytest.raises(ValueError, match="Missing, duplicate or unknown"):
            validate_frozen(original, reviewed)


def test_complete_reviews_do_not_imply_balanced_classes_or_quality():
    original = packet()
    assert not review_summary(original)["ready"]
    reviewed = combine(original, labelled(original, "aoun"), labelled(original, "nofal"))
    reviewed[0] = ReviewCase.model_validate(
        {
            **reviewed[0].model_dump(),
            "reconciled": "INSUFFICIENT_EVIDENCE",
            "reconciliation": "Fixture reviewers agreed that supporting evidence is missing.",
        }
    )
    summary = review_summary(reviewed)
    assert summary["ready"] and not summary["class_coverage_complete"]
    assert summary["reconciled_class_counts"]["INSUFFICIENT_EVIDENCE"] == 1
    assert set(summary["missing_verdict_classes"]) == {"GO", "PIVOT", "NO-GO"}
