"""Candidate construction does not establish provider labels or human checks."""

from pathlib import Path

import pytest

from jobs.prepare_training_candidates import prepare
from jobs.scoring_evaluation import fingerprint, read_examples
from shared.contracts import IdeaCard


def inputs():
    cards = [
        IdeaCard.model_validate_json(line)
        for line in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    held = read_examples(Path("eval/scoring/human-held-out.jsonl"))
    return cards, held


def test_candidates_are_deterministic_unlabelled_and_idea_disjoint():
    cards, held = inputs()
    rows = prepare(cards, held)
    again = prepare(list(reversed(cards)), held)
    assert [r.model_dump_json() for r in rows] == [r.model_dump_json() for r in again]
    assert len(rows) == 300 and len({r.idea_id for r in rows}) == 50
    assert all(r.human is None and r.draft is None and r.origin == "ai_draft" for r in rows)
    assert not {fingerprint(r.idea) for r in rows} & {fingerprint(r.idea) for r in held}
    assert not {r.idea_id for r in rows} & {r.idea_id for r in held}


def test_missing_reservations_and_duplicate_corpus_fail_before_generation():
    cards, held = inputs()
    with pytest.raises(ValueError, match="reservations"):
        prepare(cards, [])
    with pytest.raises(ValueError, match="Distinct real"):
        prepare(cards + [cards[0]], held)
