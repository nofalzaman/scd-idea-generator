import json

import httpx
from fastapi.testclient import TestClient

from services.scorer.api import LocalScorer, create_app
from shared.runtime import Settings
from tests.test_application import TOKEN
from tests.test_real_validation import model_scores, request


def test_model_replacement_during_call_abstains_instead_of_reusing_a_stale_identity() -> None:
    value = request()
    tags = []

    def respond(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            tags.append(1)
            return httpx.Response(
                200,
                json={"models": [{"name": "fixture-base", "digest": ("a" if len(tags) == 1 else "b") * 64}]},
            )
        return httpx.Response(200, json={"message": {"content": json.dumps({"scores": model_scores(value)})}})

    app = create_app(
        Settings(service_token=TOKEN),
        LocalScorer("http://fixture", "fixture-base", httpx.MockTransport(respond)),
    )
    result = TestClient(app).post(
        "/score", json=value.model_dump(mode="json"), headers={"X-Service-Token": TOKEN}
    )
    assert result.status_code == 200 and len(tags) == 2
    assert result.json()["error"] == "Model identity changed; result not reusable"
    assert all(s["score"] is None for s in result.json()["scores"])
