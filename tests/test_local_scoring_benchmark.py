import json
import sys

import pytest

from jobs import local_scoring_benchmark as benchmark
from shared.scoring import ScoreReply, abstain


def test_local_benchmark_reuses_roles_and_keeps_provider_failures_visible(tmp_path, monkeypatch):
    calls = []

    class Scorer:
        def __init__(self, url, model):
            self.model = model

        def score(self, request):
            assert "human" not in request.model_dump()
            calls.append(request)
            failed = len(calls) == 1
            return ScoreReply(
                scores=abstain(request, "Fixture missing evidence", self.model),
                attempts=1,
                error="Fixture provider failure" if failed else None,
                call_history=[{"raw_response": "invalid" if failed else "{}"}],
            )

    monkeypatch.setattr(benchmark, "model_digest", lambda url, model: "a" * 64)
    monkeypatch.setattr(benchmark, "LocalScorer", Scorer)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--model", "fixture:base", "--out", str(tmp_path)])
    benchmark.main()
    assert len(calls) == 40
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["validated_role_failures"] == 1
    assert report["raw_attempt_valid_json"] == 39
    assert report["models"]["fixture:base"]["valid_schema_rate"] < 1
    calls.clear()
    benchmark.main()
    assert not calls
    metadata = json.loads((tmp_path / "inputs.json").read_text())
    metadata["model_digest"] = "b" * 64
    (tmp_path / "inputs.json").write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="Resume identity changed"):
        benchmark.main()
