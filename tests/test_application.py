from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from services.gateway.api import COOKIE
from services.gateway.api import create_app as gateway_app
from services.store.api import create_app as store_app
from services.store.models import SessionRecord, User
from services.verdict.engine import Engine
from shared.cache import cache_key
from shared.contracts import VerdictInput
from shared.runtime import Settings

TOKEN = "native-test-service-token-32-characters"
PASSWORD = "native test password 123"


class NativeService:
    def __init__(self, client: TestClient):
        self.client = client

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        response = self.client.request(
            method, path, json=body, params=params, headers={"X-Service-Token": TOKEN}
        )
        if response.status_code >= 400:
            raise HTTPException(response.status_code, response.json().get("detail"))
        return response.json()


class RecordedWorkflow:
    """Explicit transport fixture: no claim of a real workflow/model run."""

    def __init__(self, store: NativeService):
        self.store = store

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if path == "/ready":
            return {"status": "ready"}
        if path == "/validate":
            run = self.store.call("POST", "/runs", body)
            return {
                "run_id": run["run_id"],
                "idea_id": run["idea_id"],
                "status": run["status"],
                "mode": "fixture",
            }
        raise HTTPException(501, "Workflow fixture does not implement this operation")


@pytest.fixture
def stack(tmp_path: Path) -> tuple[TestClient, TestClient, Settings]:
    settings = Settings(
        service_token=TOKEN,
        database_url=f"sqlite:///{(tmp_path / 'app.sqlite').as_posix()}",
        cookie_secure=False,
        allowed_origins=("http://localhost:5173",),
    )
    backend = TestClient(store_app(settings))
    service = NativeService(backend)
    gateway = TestClient(gateway_app(settings, service, RecordedWorkflow(service)))
    return gateway, backend, settings


def register(client: TestClient, email: str = "student@example.org") -> str:
    response = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    assert "token" not in response.json()
    assert "HttpOnly" in response.headers["set-cookie"]
    return str(response.json()["user"]["id"])


def save_profile(client: TestClient) -> dict[str, Any]:
    response = client.put(
        "/profile",
        json={
            "skills": ["python"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_authentication_passwords_sessions_and_profile_persist(
    stack: tuple[TestClient, TestClient, Settings],
) -> None:
    gateway, backend, settings = stack
    assert gateway.get("/profile").status_code == 401
    user_id = register(gateway)
    initial = save_profile(gateway)
    assert initial["version"] == 1
    assert save_profile(gateway)["version"] == 2
    with backend.app.state.database.sessions() as db:
        stored = db.scalar(select(User))
        assert stored.password_hash.startswith("$argon2") and PASSWORD not in stored.password_hash
        assert db.scalar(select(SessionRecord)).token_hash != gateway.cookies[COOKIE]
    fresh = TestClient(store_app(settings))
    assert NativeService(fresh).call("GET", f"/profiles/{user_id}")["version"] == 2
    assert gateway.post("/auth/logout").status_code == 200
    assert gateway.get("/auth/me").status_code == 401
    assert (
        gateway.post(
            "/auth/login", json={"email": "student@example.org", "password": "wrong password 123"}
        ).status_code
        == 401
    )
    assert (
        gateway.post("/auth/login", json={"email": "STUDENT@example.org", "password": PASSWORD}).status_code
        == 200
    )


def test_store_is_internal_and_csrf_origins_are_rejected(
    stack: tuple[TestClient, TestClient, Settings],
) -> None:
    gateway, backend, _ = stack
    assert backend.get("/profiles/guess").status_code == 401
    response = gateway.post(
        "/auth/register",
        json={"email": "x@example.org", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert gateway.get("/health").status_code == 200
    assert gateway.get("/ready").status_code == 200


def test_run_ownership_idempotency_and_monotonic_events(
    stack: tuple[TestClient, TestClient, Settings],
) -> None:
    gateway, backend, _ = stack
    owner = register(gateway)
    save_profile(gateway)
    body = {"title": "Developer helper", "text": "A tool for students to review API evidence."}
    response = gateway.post("/validate", json=body, headers={"Idempotency-Key": "native-request-1"})
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    # SQLite ignores VARCHAR lengths; PostgreSQL rejects an overlong browser retry ID.
    from services.store.models import RunRecord

    assert len(run_id) <= RunRecord.__table__.c.id.type.length
    assert len(run_id) == 60
    repeated = gateway.post("/validate", json=body, headers={"Idempotency-Key": "native-request-1"})
    assert repeated.json()["run_id"] == run_id
    assert (
        gateway.post(
            "/validate",
            json={**body, "title": "Different idea"},
            headers={"Idempotency-Key": "native-request-1"},
        ).status_code
        == 409
    )
    service = NativeService(backend)
    payload = {"kind": "state", "agent": "native-fixture", "message": "Observed fixture event"}

    def append(_: int) -> int:
        return int(service.call("POST", f"/runs/{run_id}/events", payload, {"user_id": owner})["sequence"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(append, range(12))) == list(range(1, 13))
    assert len(service.call("GET", f"/runs/{run_id}/events", params={"user_id": owner, "after": 8})) == 4
    gateway.post("/auth/logout")
    register(gateway, "other@example.org")
    assert gateway.get(f"/runs/{run_id}").status_code == 404
    assert gateway.get(f"/runs/{run_id}/events").status_code == 404
    assert gateway.get("/ideas").json() == []


def test_stale_session_and_profile_spoofing_are_rejected(
    stack: tuple[TestClient, TestClient, Settings],
) -> None:
    gateway, backend, _ = stack
    register(gateway)
    profile = save_profile(gateway)
    assert gateway.put("/profile", json={**profile, "user_id": "somebody-else"}).status_code == 422
    with backend.app.state.database.sessions.begin() as db:
        db.execute(update(SessionRecord).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    assert gateway.get("/profile").status_code == 401


def test_cache_key_includes_every_version_and_profile(example: VerdictInput) -> None:
    versions = {"engine": "m11@v1", "rubrics": "r1", "model": "base", "kb_snapshot": "s1"}
    key = cache_key("verdict", "one idea", example.profile, **versions)
    for field in versions:
        assert cache_key("verdict", "one idea", example.profile, **{**versions, field: "changed"}) != key
    profile = example.profile.model_copy(update={"version": 2})
    assert cache_key("verdict", "one idea", profile, **versions) != key
    assert cache_key("verdict", "one  idea", example.profile, **versions) == key


def test_completed_run_stream_reconnect_and_version_history(
    stack: tuple[TestClient, TestClient, Settings], example: VerdictInput
) -> None:
    gateway, backend, _ = stack
    owner = register(gateway)
    saved = save_profile(gateway)
    run = gateway.post(
        "/validate",
        json={"title": "Scoped developer tool", "text": "A student tool to inspect API citations."},
    ).json()
    run_id = run["run_id"]
    service = NativeService(backend)
    params = {"user_id": owner}
    with pytest.raises(HTTPException) as bad_transition:
        service.call(
            "PUT", f"/runs/{run_id}", {"status": "RUNNING", "expected_status": "WAITING_APPROVAL"}, params
        )
    assert bad_transition.value.status_code == 409
    service.call("PUT", f"/runs/{run_id}", {"status": "RUNNING", "expected_status": "QUEUED"}, params)
    service.call(
        "POST", f"/runs/{run_id}/events", {"kind": "state", "agent": "fixture", "message": "Started"}, params
    )
    value = VerdictInput.model_validate(
        {**example.model_dump(), "run_id": run_id, "idea_id": run["idea_id"], "profile": saved}
    )
    result = Engine().evaluate(value).model_dump(mode="json")
    finish = {"status": "SUCCEEDED", "expected_status": "RUNNING", "result": result}
    assert service.call("PUT", f"/runs/{run_id}", finish, params)["status"] == "SUCCEEDED"
    assert service.call("PUT", f"/runs/{run_id}", finish, params)["status"] == "SUCCEEDED"
    service.call(
        "POST",
        f"/runs/{run_id}/events",
        {"kind": "result", "agent": "fixture", "message": "Synthetic verdict ready"},
        params,
    )
    response = gateway.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": "1"})
    assert response.status_code == 200
    assert "event: result" in response.text and "id: 2" in response.text and "id: 1\n" not in response.text
    assert "event: close" in response.text
    assert gateway.get(f"/ideas/{run['idea_id']}/versions").json()[0]["verdict"]["score"] == 70.5
    saved2 = save_profile(gateway)
    assert gateway.get(f"/runs/{run_id}").json()["input"]["profile"]["version"] == 1
    second = service.call(
        "POST",
        "/runs",
        {
            "user_id": owner,
            "profile": saved2,
            "idea": gateway.get(f"/runs/{run_id}").json()["input"]["idea"],
            "idea_id": run["idea_id"],
        },
    )
    assert second["version"] == 2
    assert len(gateway.get(f"/ideas/{run['idea_id']}/versions").json()) == 2


def test_readiness_is_not_just_liveness(stack: tuple[TestClient, TestClient, Settings]) -> None:
    _, backend, _ = stack
    backend.app.state.database.engine.dispose()
    from sqlalchemy import text

    with backend.app.state.database.engine.begin() as connection:
        connection.execute(text("delete from alembic_version"))
    assert backend.get("/health").status_code == 200
    assert backend.get("/ready").status_code == 503


def test_rotating_cookies_cannot_bypass_auth_rate_limit_and_password_is_not_echoed(
    stack: tuple[TestClient, TestClient, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # All requests belong to one minute. Wall-clock rollover is tested separately;
    # crossing it here would legitimately reset the limiter during a slow CI run.
    monkeypatch.setattr("services.gateway.limits.time", SimpleNamespace(time=lambda: 1200.0))
    gateway, _, _ = stack
    for n in range(20):
        response = gateway.post(
            "/auth/login",
            json={"email": "x@example.org", "password": "shortsecret"},
            headers={"Cookie": f"{COOKIE}=attacker-rotates-{n}"},
        )
        assert response.status_code == 422
        assert "shortsecret" not in response.text
    assert (
        gateway.post(
            "/auth/login",
            json={"email": "x@example.org", "password": PASSWORD},
            headers={"Cookie": f"{COOKIE}=another-cookie"},
        ).status_code
        == 429
    )


def test_old_native_retry_id_is_reused_without_creating_another_version(
    stack: tuple[TestClient, TestClient, Settings],
) -> None:
    from services.store.models import RunRecord
    from services.store.repository import token_hash

    gateway, backend, _ = stack
    owner = register(gateway)
    profile = save_profile(gateway)
    service = NativeService(backend)
    body = {
        "user_id": owner,
        "profile": profile,
        "idea": {"title": "Legacy native run", "text": "A transport test for existing native data."},
        "request_id": "legacy-native-key",
    }
    created = service.call("POST", "/runs", body)
    old_id = "run_" + token_hash(owner + ":legacy-native-key")
    assert len(token_hash("session-token")) == 64
    with backend.app.state.database.sessions.begin() as db:
        db.execute(update(RunRecord).where(RunRecord.id == created["run_id"]).values(id=old_id))
    repeated = service.call("POST", "/runs", body)
    assert repeated["run_id"] == old_id and repeated["idea_id"] == created["idea_id"]
    assert len(service.call("GET", f"/ideas/{created['idea_id']}/versions", params={"user_id": owner})) == 1
