from fastapi.testclient import TestClient

from services.verdict.api import create_app
from shared.contracts import VerdictInput
from shared.runtime import Settings


def test_verdict_http_contract_is_internal_and_reproduces_example(example: VerdictInput) -> None:
    token = "native-test-service-token-32-characters"
    client = TestClient(create_app(Settings(service_token=token)))
    assert client.get("/ready").status_code == 200
    assert client.post("/verdict", json=example.model_dump(mode="json")).status_code == 401
    response = client.post(
        "/verdict", json=example.model_dump(mode="json"), headers={"X-Service-Token": token}
    )
    assert response.status_code == 200
    assert response.json()["score"] == 70.5 and response.json()["stability"] == "BORDERLINE"
