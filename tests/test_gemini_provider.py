import json

import httpx
import pytest

from services.tools.gemini import score
from tests.test_real_validation import request


@pytest.mark.parametrize("status", [200, 429])
def test_gemini_adapter_validates_outputs_and_hides_provider_errors(monkeypatch, status):
    original = httpx.Client
    calls = []

    def handler(req):
        calls.append(json.loads(req.content))
        assert req.headers["x-goog-api-key"] == "fixture-private-key"
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "fixture-private-key"}})
        content = json.dumps(
            {
                "scores": [
                    {
                        "dimension": "demand_pain",
                        "score": None,
                        "confidence": 0,
                        "evidence_ids": [],
                        "reason": "Insufficient evidence",
                        "support": [],
                    }
                ]
            }
        )
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": content}]}}],
                "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10},
            },
        )

    def client(*args, **kwargs):
        if "transport" not in kwargs:
            kwargs["transport"] = httpx.MockTransport(handler)
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    result = score(request(), "fixture-private-key", "gemini-3.5-flash-lite")
    assert "fixture-private-key" not in result.model_dump_json()
    assert len(calls) == 1
    assert not result.cost_measured
    assert result.call_history[0]["provider"] == "gemini"
    assert calls[0]["generationConfig"]["maxOutputTokens"] == 700
    assert (
        calls[0]["generationConfig"]["responseJsonSchema"]["$defs"]["RawScore"]["properties"]["confidence"][
            "maximum"
        ]
        == 1
    )
    if status == 200:
        assert result.error is None and result.tokens_in == 20
    else:
        assert result.error and all(s.score is None for s in result.scores)
        assert result.call_history[0]["provider_status"] == 429


def test_scorer_fallback_combines_usage_without_local_identity_on_hosted_scores(monkeypatch):
    from fastapi.testclient import TestClient

    from services.scorer.api import LocalScorer, create_app
    from shared.runtime import Settings
    from shared.scoring import ScoreReply, abstain
    from tests.test_application import TOKEN

    value = request()

    class Tools:
        def call(self, method, path, body):
            assert path == "/score-hosted"
            return ScoreReply(
                scores=abstain(value, "Thin evidence", "gemini-3.5-flash-lite"),
                attempts=1,
                tokens_in=5,
                tokens_out=3,
            ).model_dump(mode="json")

    def local(req):
        if req.url.path == "/api/tags":
            return httpx.Response(503)
        return httpx.Response(200, json={"message": {"content": "invalid"}})

    monkeypatch.setenv("GEMINI_FALLBACK_ENABLED", "true")
    monkeypatch.setattr("services.scorer.api.ServiceClient", lambda *args, **kwargs: Tools())
    app = create_app(
        Settings(service_token=TOKEN, urls={"tools": "http://tools"}),
        LocalScorer("http://fixture", "fixture-base", httpx.MockTransport(local)),
    )
    response = TestClient(app).post(
        "/score", json=value.model_dump(mode="json"), headers={"X-Service-Token": TOKEN}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["fallback"] == "used" and result["attempts"] == 3
    assert result["tokens_in"] == 5 and result["tokens_out"] == 3
    assert result["cost_measured"] is False
    assert result["scores"][0]["model"] == "gemini-3.5-flash-lite"
    assert "scoring_identity" not in result["scores"][0]["features"]
