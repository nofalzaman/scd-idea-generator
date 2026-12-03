"""Synthetic labels here are transport fixtures, not training data or human checks."""

import json

import httpx
import pytest

from jobs.draft_training_labels import run
from services.tools.gemini import identity
from shared.scoring import ScoreReply, ScoreRequest, abstain
from tests.test_scoring_evaluation import example


def candidate(identifier="train"):
    row = example(
        identifier=identifier,
        idea_id=identifier,
        text="A separate training-only prototype for test fixtures " + identifier,
    )
    row.human = None
    return row


def test_success_is_reused_without_sending_or_inventing_human_reviews(tmp_path):
    model = "gemini-fixture"
    observed = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=identity(model))
        body = json.loads(request.content)
        assert set(body) == {"role", "idea", "profile", "evidence", "features"}
        assert "human" not in body and "draft" not in body
        observed.append(body)
        value = ScoreRequest.model_validate(body)
        scores = [
            s.model_copy(update={"features": {"hosted_identity": identity(model)}})
            for s in abstain(value, "Fixture insufficient evidence", model)
        ]
        return httpx.Response(200, json=ScoreReply(scores=scores, attempts=1).model_dump(mode="json"))

    with httpx.Client(base_url="http://fixture", transport=httpx.MockTransport(handler)) as client:
        first = run([candidate()], [example(identifier="held")], client, tmp_path, model, pause=0)
        second = run([candidate()], [example(identifier="held")], client, tmp_path, model, pause=0)
    assert first["complete"] and second["requests_this_run"] == 0
    assert second["provider_attempts_charged"] == 1 and len(observed) == 1
    row = json.loads((tmp_path / "training-labelled.jsonl").read_text())
    assert row["human"] is None and row["draft"]["provider_model"] == model
    assert row["origin"] == "ai_draft" and row["draft"]["score"] is None


def test_quota_stops_before_another_request_and_keeps_incomplete_rows(tmp_path):
    model = "gemini-fixture"
    posts = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=identity(model))
        posts.append(request)
        value = ScoreRequest.model_validate_json(request.content)
        return httpx.Response(
            200,
            json=ScoreReply(
                scores=abstain(value, "Unavailable", model),
                attempts=1,
                error="Hosted provider unavailable",
                call_history=[{"provider_status": 429}],
            ).model_dump(mode="json"),
        )

    with httpx.Client(base_url="http://fixture", transport=httpx.MockTransport(handler)) as client:
        result = run(
            [candidate("one"), candidate("two")],
            [example(identifier="held")],
            client,
            tmp_path,
            model,
            pause=0,
        )
    assert len(posts) == 1 and result["stopped"] == "provider_quota_error"
    assert result["labelled_rows"] == 0 and not result["complete"]
    assert result["provider_attempts_charged"] == 1


def test_resume_rejects_changed_prompt_and_budget_is_checked_before_request(tmp_path):
    model = "gemini-fixture"
    posts = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=identity(model))
        posts.append(request)
        return httpx.Response(503)

    with httpx.Client(base_url="http://fixture", transport=httpx.MockTransport(handler)) as client:
        result = run(
            [candidate("one"), candidate("two")],
            [example(identifier="held")],
            client,
            tmp_path,
            model,
            pause=0,
            max_attempts=2,
        )
        assert result["provider_attempts_charged"] == 2 and len(posts) == 1
        assert result["stopped"] == "provider_attempt_budget_exhausted"
        meta = json.loads((tmp_path / "inputs.json").read_text())
        meta["provider_identity"]["prompt_version"] = "older"
        (tmp_path / "inputs.json").write_text(json.dumps(meta))
        with pytest.raises(ValueError, match="Resume inputs"):
            run(
                [candidate("one"), candidate("two")],
                [example(identifier="held")],
                client,
                tmp_path,
                model,
                pause=0,
                max_attempts=2,
            )
    assert len(posts) == 1
