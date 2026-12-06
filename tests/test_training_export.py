"""Synthetic teacher journals test audit rules; they are not actual training evidence."""

import json

import pytest

from jobs.draft_training_labels import digest
from jobs.export_training_chats import assemble, partition_chats, request_for
from jobs.scoring_evaluation import DraftScore
from shared.scoring import ScoreReply, abstain
from tests.test_scoring_evaluation import example


def batch(path, original, held, reason="Fixture insufficient evidence"):
    path.mkdir()
    identity = {
        "model": "gemini-fixture",
        "prompt_version": "fixture",
        "implementation_digest": "fixture",
        "rubrics_digest": "fixture",
    }
    meta = {
        "candidate_sha256": digest([original.model_dump(mode="json")]),
        "held_out_sha256": digest([held.model_dump(mode="json")]),
        "provider_identity": identity,
    }
    (path / "inputs.json").write_text(json.dumps(meta))
    request = request_for(original)
    scores = [
        s.model_copy(update={"features": {"hosted_identity": identity}})
        for s in abstain(request, reason, "gemini-fixture")
    ]
    reply = ScoreReply(scores=scores, attempts=1)
    (path / "calls.jsonl").write_text(
        json.dumps(
            {
                "request_sha256": digest(request.model_dump(mode="json")),
                "success": True,
                "attempts_charged": 1,
                "reply": reply.model_dump(mode="json"),
            }
        )
        + "\n"
    )
    row = original.model_copy(deep=True)
    row.draft = DraftScore(provider_model="gemini-fixture", score=None, evidence_ids=[], reason=reason)
    (path / "training-labelled.jsonl").write_text(row.model_dump_json() + "\n")
    return path


def inputs():
    original = example("train", "train", "A separate training-only task with a fixed prototype scope.")
    original.human = None
    return original, example("held", "held")


def test_audited_export_preserves_origin_and_excludes_human_targets(tmp_path):
    original, held = inputs()
    source = batch(tmp_path / "batch", original, held)
    rows, report, chats = assemble([original], [held], [source], diagnostics=1)
    assert rows[0].human is None and rows[0].origin == "ai_draft"
    assert report["provider_attempts_charged"] == 2
    assert report["human_labels_used_for_training"] == 0
    assert held.human.reason not in json.dumps(chats)
    assert chats[0]["messages"][-1]["role"] == "assistant"
    assert json.loads(chats[0]["messages"][-1]["content"])["scores"][0]["score"] is None
    with pytest.raises(ValueError, match="cap exceeded"):
        assemble([original], [held], [source], diagnostics=400)


def test_export_rejects_changed_labels_and_overwriting_accepted_labels(tmp_path):
    original, held = inputs()
    first = batch(tmp_path / "first", original, held)
    second = batch(tmp_path / "second", original, held, "A different unsupported target explanation")
    with pytest.raises(ValueError, match="overwrite"):
        assemble([original], [held], [first, second])
    path = first / "training-labelled.jsonl"
    row = json.loads(path.read_text())
    row["draft"]["reason"] = "Tampered label differs from the teacher"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="differs from"):
        assemble([original], [held], [first])


def test_validation_split_reserves_whole_ideas():
    chats = [{"idea_id": idea, "role": role} for idea in ["a", "b", "c", "d"] for role in ["demand", "risk"]]
    train, validation = partition_chats(chats)
    assert not {r["idea_id"] for r in train} & {r["idea_id"] for r in validation}
    assert len(train) + len(validation) == len(chats)
    assert len(validation) == 2


def test_export_rejects_impossible_attempt_accounting(tmp_path):
    original, held = inputs()
    source = batch(tmp_path / "batch", original, held)
    path = source / "calls.jsonl"
    row = json.loads(path.read_text())
    row["attempts_charged"] = -1
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="ledger entry"):
        assemble([original], [held], [source])
