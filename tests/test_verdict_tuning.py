import json
from pathlib import Path

import pytest

from jobs.verdict_tuning import Observation, candidates, digest, load_observations, predictions, search
from services.verdict.engine import EngineConfig, load_config
from shared.contracts import Decision
from tests.test_verdict import revised, with_scores


def higher_go():
    data = load_config().model_dump(mode="json")
    data["thresholds"]["T_go"] = 75
    return EngineConfig.model_validate(data)


def test_search_prioritizes_unsafe_go_and_prefers_baseline_on_ties(example):
    value = with_scores(example, [3.6] * 6)
    rows = [Observation("fixture", value, Decision.NO_GO)]
    selected, audit = search(rows, load_config(), [higher_go()])
    assert selected.thresholds.T_go == 75
    assert audit[0]["unsafe_go"] == 1 and audit[1]["unsafe_go"] == 0
    # Both remain disagreements, but preventing unsafe GO has priority.
    assert audit[0]["errors"] == audit[1]["errors"] == 1
    rows = [Observation("fixture", value, Decision.INSUFFICIENT)]
    selected, _ = search(rows, load_config(), [load_config()])
    assert selected == load_config()


def test_grid_never_bypasses_missing_evidence_or_score_abstention(example):
    unsupported = revised(with_scores(example, [None] * 6), evidence=[])
    missing = with_scores(example, [None] * 6)
    for value in (unsupported, missing):
        rows = [Observation("fixture", value, Decision.GO)]
        for config in candidates(load_config()):
            assert predictions(config, rows)["fixture"][value.idea_id] == Decision.INSUFFICIENT
    changed = higher_go().model_dump(mode="json")
    changed["thresholds"]["confidence"] = 0.1
    with pytest.raises(ValueError, match="confidence"):
        search(rows, load_config(), [EngineConfig.model_validate(changed)])


def test_recorded_scores_reproduce_baseline_and_tampering_is_rejected(tmp_path):
    root = Path("docs/evidence/verdict-reviews/exploratory-20261205")
    provenance_path = Path("docs/evidence/verdict-reviews/tuning-input-provenance.json")
    cases = Path("eval/scoring/final-submitted-verdict-reviews.jsonl")
    ref = Path("eval/scoring/verdict-review-cases.jsonl")
    rows = load_observations(cases, root / "outcomes.jsonl", provenance_path, ref)
    assert len(rows) == 24 and len({r.value.idea_id for r in rows}) == 12
    altered = tmp_path / "changed.jsonl"
    altered.write_bytes((root / "outcomes.jsonl").read_bytes() + b"\n")
    with pytest.raises(ValueError, match="identity"):
        load_observations(cases, altered, provenance_path, ref)
    # Even a caller updating the outer hash cannot omit a recorded case silently.
    altered.write_text(
        (root / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8"
    )
    meta = json.loads(provenance_path.read_text(encoding="utf-8"))
    meta["public_journal_sha256"] = digest(altered)
    provenance = tmp_path / "changed-provenance.json"
    provenance.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="every frozen case"):
        load_observations(cases, altered, provenance, ref)
