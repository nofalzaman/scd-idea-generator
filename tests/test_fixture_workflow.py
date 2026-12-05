from contextlib import ExitStack
from pathlib import Path

from fastapi.testclient import TestClient

from services.gateway.api import create_app as gateway_app
from services.orchestrator.api import create_app as workflow_app
from services.store.api import create_app as store_app
from services.verdict.api import create_app as verdict_app
from shared.runtime import Settings
from tests.test_application import TOKEN, NativeService, register, save_profile


def test_native_four_service_fixture_path_and_profile_change(tmp_path: Path) -> None:
    settings = Settings(
        service_token=TOKEN,
        database_url=f"sqlite:///{(tmp_path / 'native.sqlite').as_posix()}",
        cookie_secure=False,
        mode="fixture",
    )
    with ExitStack() as clients:
        store = NativeService(clients.enter_context(TestClient(store_app(settings))))
        verdict = NativeService(clients.enter_context(TestClient(verdict_app(settings))))
        workflow = NativeService(clients.enter_context(TestClient(workflow_app(settings, store, verdict))))
        gateway = clients.enter_context(TestClient(gateway_app(settings, store, workflow)))
        register(gateway)
        saved = save_profile(gateway)
        idea = {
            "title": "Fixture contract request",
            "text": "This request checks the wired contract, not market viability.",
        }
        started = gateway.post("/validate", json=idea)
        assert started.status_code == 202
        run = gateway.get(f"/runs/{started.json()['run_id']}").json()
        assert run["status"] == "SUCCEEDED"
        assert run["result"]["synthetic"] and run["result"]["score"] == 70.5
        assert run["result"]["verdict"] == "GO"
        short = {k: v for k, v in saved.items() if k not in ("version", "user_id")}
        short.update(hours_per_week=2, weeks_available=10, team_size=1)
        assert gateway.put("/profile", json=short).status_code == 200
        second = gateway.post("/validate", json=idea).json()
        changed = gateway.get(f"/runs/{second['run_id']}").json()
        assert changed["result"]["verdict"] == "NO-GO"
        assert "gap 80" in changed["result"]["explanation"]


def test_real_mode_never_silently_returns_fixture(tmp_path: Path) -> None:
    settings = Settings(
        service_token=TOKEN,
        database_url=f"sqlite:///{(tmp_path / 'native.sqlite').as_posix()}",
        cookie_secure=False,
        mode="real",
    )
    with ExitStack() as clients:
        store = NativeService(clients.enter_context(TestClient(store_app(settings))))
        verdict = NativeService(clients.enter_context(TestClient(verdict_app(settings))))
        workflow = NativeService(clients.enter_context(TestClient(workflow_app(settings, store, verdict))))
        gateway = clients.enter_context(TestClient(gateway_app(settings, store, workflow)))
        register(gateway)
        save_profile(gateway)
        assert (
            gateway.post(
                "/validate",
                json={"title": "A real idea", "text": "No real evidence workflow is connected yet."},
            ).status_code
            == 503
        )
        assert gateway.get("/ideas").json() == []
