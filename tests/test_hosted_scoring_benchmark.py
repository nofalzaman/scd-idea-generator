"""Synthetic benchmark fixtures; no external model requests."""

import json
import sys

import httpx

from jobs import hosted_scoring_benchmark as benchmark
from services.tools.gemini import identity
from shared.scoring import ScoreReply, ScoreRequest, abstain
from tests.test_scoring_evaluation import example


def test_resume_reuses_responses_and_never_exports_human_labels(monkeypatch, tmp_path):
    rows = [example()]
    examples = tmp_path / "examples.jsonl"
    examples.write_text(rows[0].model_dump_json() + "\n", encoding="utf-8")
    monkeypatch.setenv("SERVICE_TOKEN", "fixture-token")
    monkeypatch.setattr(benchmark, "verify_corpus", lambda *args: None)
    calls = []
    original = httpx.Client

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=identity("gemini-fixture"))
        body = json.loads(request.content)
        assert "human" not in body and "draft" not in body
        assert "reviewer" not in request.content.decode()
        calls.append(body)
        value = ScoreRequest.model_validate(body)
        return httpx.Response(
            200,
            json=ScoreReply(
                scores=[
                    s.model_copy(update={"features": {"hosted_identity": identity("gemini-fixture")}})
                    for s in abstain(value, "Fixture abstention", "gemini-fixture")
                ],
                attempts=1,
            ).model_dump(mode="json"),
        )

    monkeypatch.setattr(
        benchmark.httpx, "Client", lambda **kw: original(**kw, transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark",
            "--examples",
            str(examples),
            "--out",
            str(tmp_path / "out"),
            "--model",
            "gemini-fixture",
            "--pause",
            "0",
        ],
    )
    benchmark.main()
    benchmark.main()
    assert len(calls) == 1
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["new_role_requests"] == 0
    assert report["models"]["gemini-fixture"]["complete"]
    assert report["models"]["gemini-fixture"]["total_cost_usd_observed"] is None
    meta = tmp_path / "out" / "inputs.json"
    saved = json.loads(meta.read_text())
    saved["provider_identity"]["prompt_version"] = "older-prompt"
    meta.write_text(json.dumps(saved))
    import pytest

    with pytest.raises(ValueError, match="Resume inputs/model/prompt"):
        benchmark.main()
    assert len(calls) == 1


def test_provider_failure_remains_incomplete_without_caching_a_success(monkeypatch, tmp_path):
    import pytest

    row = example()
    examples = tmp_path / "examples.jsonl"
    examples.write_text(row.model_dump_json() + "\n", encoding="utf-8")
    monkeypatch.setenv("SERVICE_TOKEN", "fixture-token")
    monkeypatch.setattr(benchmark, "verify_corpus", lambda *args: None)
    original = httpx.Client

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json=identity("gemini-fixture"))
        value = ScoreRequest.model_validate_json(request.content)
        return httpx.Response(
            200,
            json=ScoreReply(
                scores=abstain(value, "Unavailable", "gemini-fixture"),
                attempts=1,
                error="Hosted provider unavailable",
                validation_errors=["provider_error"],
            ).model_dump(mode="json"),
        )

    monkeypatch.setattr(
        benchmark.httpx, "Client", lambda **kw: original(**kw, transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark",
            "--examples",
            str(examples),
            "--out",
            str(tmp_path / "out"),
            "--model",
            "gemini-fixture",
            "--pause",
            "0",
        ],
    )
    with pytest.raises(SystemExit) as stopped:
        benchmark.main()
    assert stopped.value.code == 2
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["models"]["gemini-fixture"]["missing"] == 1
    assert not report["models"]["gemini-fixture"]["complete"]
    assert not (tmp_path / "out" / "responses.jsonl").exists()
    failure = json.loads((tmp_path / "out" / "last-failure.json").read_text())
    assert failure["validation_errors"] == ["provider_error"]
