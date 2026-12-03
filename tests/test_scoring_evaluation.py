"""Synthetic labels in these unit tests are not human evaluation evidence."""

import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from jobs.scoring_evaluation import (
    Example,
    Prediction,
    VerdictCase,
    compare_scores,
    main,
    partition,
    readiness,
    strict_json,
    verdict_comparison,
    verify_corpus,
    verify_held_out,
)
from shared.contracts import Decision, Dimension, IdeaCard


def example(identifier="one", idea_id="idea-a", text="A test idea for repository review assistance."):
    return Example.model_validate(
        {
            "example_id": identifier,
            "idea_id": idea_id,
            "idea": {"title": "Test idea", "text": text},
            "profile": {
                "user_id": "fixture",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": [],
            },
            "dimension": "demand_pain",
            "rubric_version": "demand_pain@v1",
            "origin": "ai_draft",
            "evidence": [
                {
                    "evidence_id": "card#chunk",
                    "card_id": "card",
                    "quote": "A test excerpt.",
                    "source": "github",
                    "url": "https://example.org/card",
                    "independent_source": "test",
                    "retrieved_at": "2026-12-01T00:00:00Z",
                }
            ],
            "human": {
                "reviewer": "Aoun",
                "score": 3.0,
                "evidence_ids": ["card#chunk"],
                "reason": "Fixture label for testing only.",
            },
        }
    )


def prediction(row, score=3.0, ids=None, model="base"):
    return Prediction(
        example_id=row.example_id,
        model=model,
        latency_ms=40,
        cost_usd=0.002,
        raw_output=json.dumps(
            {
                "dimension": row.dimension,
                "score": score,
                "confidence": 0 if score is None else 0.8,
                "evidence_ids": ids if ids is not None else ([] if score is None else ["card#chunk"]),
                "reason": "Fixture response",
                "rubric_version": row.rubric_version,
                "model": model,
            }
        ),
    )


def test_aliases_and_all_dimensions_stay_together_and_reserved_ideas_are_excluded():
    a = example()
    alias = example("alias", "other-id", "  A TEST IDEA for repository review assistance.  ")
    b = example("two", "idea-b", "A distinct inventory idea for a small shop.")
    rows = [a, alias, b]
    train, test = partition(rows, [])
    assert ({"one", "alias"} <= {r.example_id for r in train}) != (
        {"one", "alias"} <= {r.example_id for r in test}
    )
    assert partition(list(reversed(rows)), [])[0] == list(reversed(train))
    reserved = VerdictCase(idea_id="reserved-alias", idea=alias.idea)
    with pytest.raises(ValueError, match="Verdict evaluation"):
        partition(rows, [reserved])
    changed = example("three", "idea-a", "A different meaning under the same identity.")
    with pytest.raises(ValueError, match="different idea texts"):
        partition(rows + [changed], [])


def test_invalid_missing_and_unknown_citations_cannot_inflate_agreement():
    rows = [example(str(i)) for i in range(5)]
    good = prediction(rows[0])
    invalid = prediction(rows[1]).model_copy(update={"raw_output": "{invalid"})
    foreign = prediction(rows[2], ids=["invented#id"])
    abstention = prediction(rows[3], score=None)
    report = compare_scores(rows, [good, invalid, foreign, abstention], ["base", "tuned"])["models"]
    base = report["base"]
    assert base["missing"] == 1 and base["valid_json_rate"] == 0.6
    assert base["valid_evidence_response_rate"] == 0.4
    assert base["real_evidence_id_share"] == 0.5
    assert base["within_one_all_numeric_labels"] == 0.2
    assert base["numeric_coverage"] == 0.2 and base["mae_on_valid_numeric_pairs"] == 0
    assert report["tuned"]["missing"] == 5
    assert report["tuned"]["mae_on_valid_numeric_pairs"] is None


def test_duplicates_unknown_predictions_and_unreviewed_data_fail_closed():
    row = example()
    p = prediction(row)
    with pytest.raises(ValueError, match="Duplicate"):
        compare_scores([row], [p, p], ["base"])
    with pytest.raises(ValueError, match="unknown"):
        compare_scores([row], [p.model_copy(update={"example_id": "other"})], ["base"])
    row.human = None
    with pytest.raises(ValueError, match="human-checked"):
        compare_scores([row], [], ["base"])
    assert not readiness([row], [row])["ready"]
    with pytest.raises(ValidationError):
        Prediction(example_id="x", model="base", raw_output="{}", latency_ms=float("nan"), cost_usd=0)


def test_review_must_cite_real_ids_and_abstentions_are_measured_separately():
    row = example()
    data = row.model_dump(mode="json")
    data["human"]["evidence_ids"] = ["fake"]
    with pytest.raises(ValidationError, match="known IDs"):
        Example.model_validate(data)
    row.human.score = None
    result = compare_scores([row], [prediction(row, score=None)], ["base"])["models"]["base"]
    assert result["correct_abstention_rate"] == 1 and result["numeric_coverage"] is None


def test_verdict_matrices_count_dangerous_go_and_require_reconciliation_and_paired_cases():
    row = example()
    case = VerdictCase(
        idea_id=row.idea_id,
        idea=row.idea,
        aoun=Decision.NO_GO,
        nofal=Decision.PIVOT,
        reconciled=Decision.NO_GO,
        reconciliation="Fixture evidence establishes a blocker.",
    )
    report = verdict_comparison(
        [case], {"before": {case.idea_id: Decision.GO}, "after": {case.idea_id: Decision.NO_GO}}
    )
    assert report["versions"]["before"]["human_no_go_predicted_go"] == 1
    assert report["versions"]["after"]["agreement"] == 1
    assert report["independent_agreement"] == 0
    with pytest.raises(ValueError, match="exact same"):
        verdict_comparison([case], {"missing": {}})
    with pytest.raises(ValidationError, match="reconciliation"):
        VerdictCase(
            idea_id="x", idea=row.idea, aoun=Decision.GO, nofal=Decision.NO_GO, reconciled=Decision.GO
        )


def test_all_six_dimensions_have_separate_registered_rubric_identities():
    for dimension in Dimension:
        row = example().model_dump(mode="json")
        row.update(dimension=dimension.value, rubric_version=f"{dimension.value}@v1")
        assert Example.model_validate(row).dimension == dimension


def test_held_out_provenance_allows_review_updates_but_never_training_or_changed_evidence():
    train = example()
    test = example("two", "idea-b", "A distinct inventory idea for a small shop.")
    reviewed = test.model_copy(deep=True)
    reviewed.human.score = 4.0
    verify_held_out([reviewed], [train], [test])
    with pytest.raises(ValueError, match="Training ideas"):
        verify_held_out([train], [train], [test])
    reviewed.evidence[0].quote = "A different excerpt chosen after seeing model predictions."
    with pytest.raises(ValueError, match="frozen test split"):
        verify_held_out([reviewed], [train], [test])


@pytest.mark.parametrize("raw", ['{"score": NaN}', '{"score": 1, "score": 5}', '{"cost": Infinity}'])
def test_nonstandard_or_ambiguous_json_is_invalid(raw):
    with pytest.raises(ValueError):
        strict_json(raw)


@pytest.mark.parametrize(
    "field,value",
    [
        ("evidence_id", "invented#chunk"),
        ("quote", "Changed text"),
        ("source", "other"),
        ("independent_source", "other"),
    ],
)
def test_ids_and_excerpts_must_match_real_snapshot_not_just_the_example(field, value):
    row = Example.model_validate_json(Path("eval/scoring/format-example.json").read_text(encoding="utf-8"))
    card = IdeaCard.model_validate_json(
        Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    verify_corpus([row], [card])
    setattr(row.evidence[0], field, value)
    with pytest.raises(ValueError, match="corpus snapshot"):
        verify_corpus([row], [card])


def test_cli_split_and_compare_bind_corpus_and_keep_missing_predictions(tmp_path, monkeypatch, capsys):
    original = Example.model_validate_json(
        Path("eval/scoring/format-example.json").read_text(encoding="utf-8")
    )
    rows = []
    for i in range(3):
        row = original.model_copy(deep=True)
        row.example_id = f"test-{i}"
        row.idea_id = f"idea-{i}"
        row.idea.text = f"A unique synthetic unit-test idea number {i} with changed scope."
        row.human = example().human.model_copy(update={"evidence_ids": [row.evidence[0].evidence_id]})
        rows.append(row)
    inputs = tmp_path / "examples.jsonl"
    inputs.write_text("".join(r.model_dump_json() + "\n" for r in rows))
    reserved = tmp_path / "reserved.jsonl"
    reserved.write_text(VerdictCase(idea_id="reserved", idea=original.idea).model_dump_json() + "\n")
    corpus = tmp_path / "corpus.jsonl"
    corpus.write_text(
        Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()[0] + "\n"
    )
    split = tmp_path / "split"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "eval",
            "split",
            "--examples",
            str(inputs),
            "--reserved-verdicts",
            str(reserved),
            "--out",
            str(split),
            "--corpus",
            str(corpus),
        ],
    )
    main()
    assert not json.loads((split / "readiness.json").read_text(encoding="utf-8"))["ready"]
    prediction_file = tmp_path / "predictions.jsonl"
    prediction_file.write_text("")
    report = tmp_path / "report.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "eval",
            "compare",
            "--examples",
            str(split / "test.jsonl"),
            "--split",
            str(split),
            "--corpus",
            str(corpus),
            "--predictions",
            str(prediction_file),
            "--models",
            "unavailable",
            "--out",
            str(report),
        ],
    )
    main()
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["models"]["unavailable"]["missing"] == 1
    assert result["models"]["unavailable"]["mae_on_valid_numeric_pairs"] is None
    frozen = split / "test.jsonl"
    original_bytes = frozen.read_bytes()
    frozen.write_bytes(original_bytes + b"\n")
    with pytest.raises(ValueError, match="Frozen split files changed"):
        main()
    frozen.write_bytes(original_bytes)
    corpus.write_text(corpus.read_text(encoding="utf-8") + "\n")
    with pytest.raises(ValueError, match="same frozen corpus"):
        main()


def test_imported_human_packet_is_reserved_from_training():
    from jobs.prepare_scoring_data import check_separation
    from jobs.scoring_evaluation import read_examples

    rows = read_examples(Path("eval/scoring/human-held-out.jsonl"))
    assert len(rows) == 60
    check_separation([], rows)
    with pytest.raises(ValueError, match="held-out idea"):
        check_separation([rows[0]], rows)
    alias = rows[0].model_copy(deep=True)
    alias.idea_id = "disguised-training-idea"
    alias.example_id = "different-example-id"
    with pytest.raises(ValueError, match="wording alias"):
        check_separation([alias], rows)


def test_unknown_provider_cost_is_reported_as_unknown():
    row = example()
    observed = prediction(row).model_copy(update={"cost_usd": None})
    report = compare_scores([row], [observed], ["base"])["models"]["base"]
    assert report["cost_measurements"] == 0
    assert report["total_cost_usd_observed"] is None
    assert report["cost_per_expected_score_usd"] is None
