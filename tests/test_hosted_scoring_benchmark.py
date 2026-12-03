"""Synthetic benchmark fixtures; no external model requests."""

import json
import sys

import httpx

from jobs import hosted_scoring_benchmark as benchmark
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
        body = json.loads(request.content)
        assert "human" not in body and "draft" not in body
        assert "reviewer" not in request.content.decode()
        calls.append(body)
        value = ScoreRequest.model_validate(body)
        return httpx.Response(
            200,
            json=ScoreReply(
                scores=abstain(value, "Fixture abstention", "gemini-fixture"),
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
