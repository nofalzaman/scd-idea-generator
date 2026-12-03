from pathlib import Path

import pytest

from jobs.verdict_review import ReviewCase, combine, context, read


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
