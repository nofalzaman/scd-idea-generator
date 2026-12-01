from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.gateway.api import COOKIE, create_app
from services.orchestrator.api import create_app as orchestrator_app
from shared.runtime import Settings
from tests.test_application import TOKEN, NativeService
from tests.test_real_validation import system


class DecisionServices:
    def __init__(self) -> None:
        self.decisions: list[dict[str, Any]] = []

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if path == "/auth/session":
            return {"id": "session-owner", "email": "test@example.invalid"}
        if method == "GET" and path == "/runs/owned" and params == {"user_id": "session-owner"}:
            return {"run_id": "owned"}
        if method == "POST" and path in ("/runs/owned/approve", "/runs/owned/answer"):
            self.decisions.append({"path": path, "body": body})
            return {"run_id": "owned", "status": "RUNNING", "mode": "real"}
        raise HTTPException(404, "Run not found")


@pytest.mark.parametrize(
    "action,body",
    [
        ("approve", {"approved": False}),
        ("approve", {"approved": True}),
        ("answer", {"target_customer": "Small teams", "estimated_hours": 0}),
    ],
)
def test_session_owner_is_bound_to_each_decision(action: str, body: dict[str, Any]) -> None:
    services = DecisionServices()
    gateway = TestClient(create_app(Settings(service_token=TOKEN), services, services))
    gateway.cookies.set(COOKIE, "opaque-test-session")
    assert gateway.post(f"/runs/owned/{action}", json=body).status_code == 202
    assert services.decisions[-1]["body"] == {**body, "user_id": "session-owner"}
    assert gateway.post(f"/runs/other/{action}", json=body).status_code == 404
    assert len(services.decisions) == 1


@pytest.mark.parametrize(
    "action,body",
    [
        ("approve", {"approved": "yes"}),
        ("approve", {"approved": True, "user_id": "another-user"}),
        ("answer", {}),
        ("answer", {"estimated_hours": -1}),
        ("answer", {"target_customer": "Teams", "user_id": "another-user"}),
    ],
)
def test_invalid_or_forged_decision_never_reaches_workflow(action: str, body: dict[str, Any]) -> None:
    services = DecisionServices()
    gateway = TestClient(create_app(Settings(service_token=TOKEN), services, services))
    gateway.cookies.set(COOKIE, "opaque-test-session")
    assert gateway.post(f"/runs/owned/{action}", json=body).status_code == 422
    assert not services.decisions


def test_anonymous_user_cannot_approve() -> None:
    services = DecisionServices()
    gateway = TestClient(create_app(Settings(service_token=TOKEN), services, services))
    assert gateway.post("/runs/owned/approve", json={"approved": True}).status_code == 401
    assert not services.decisions


@pytest.mark.parametrize("approved", [False, True])
def test_native_authenticated_pause_answer_and_approval_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, approved: bool
) -> None:
    # Actual routes/store/state machine with explicitly mocked KB/model transports.
    monkeypatch.setenv("RUN_TOKEN_BUDGET", "1")
    flow, _, store, kb, agents = system(tmp_path)
    settings = Settings(service_token=TOKEN, cookie_secure=False, mode="real")
    workflow = NativeService(TestClient(orchestrator_app(settings, store, flow.verdict, kb, agents)))
    gateway = TestClient(create_app(settings, store, workflow))
    assert (
        gateway.post(
            "/auth/login",
            json={
                "email": "workflow@example.test",
                "password": "test-password-1234",
            },
        ).status_code
        == 200
    )
    started = gateway.post(
        "/validate",
        json={
            "title": "Native decision transport test",
            "text": "A small tool for developer workflows.",
        },
    )
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    assert gateway.get(f"/runs/{run_id}").json()["status"] == "WAITING_CLARIFICATION"
    assert gateway.post(f"/runs/{run_id}/approve", json={"approved": True}).status_code == 409
    assert (
        gateway.post(
            f"/runs/{run_id}/answer",
            json={
                "target_customer": "Small teams",
                "estimated_hours": 20,
            },
        ).status_code
        == 202
    )
    assert gateway.get(f"/runs/{run_id}").json()["status"] == "WAITING_APPROVAL"
    assert agents.calls == 0
    assert gateway.post(f"/runs/{run_id}/approve", json={"approved": approved}).status_code == 202
    final = gateway.get(f"/runs/{run_id}").json()
    assert final["status"] == ("SUCCEEDED" if approved else "DECLINED")
    assert agents.calls == int(approved)
