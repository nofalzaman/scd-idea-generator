from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.gateway.api import create_app
from shared.runtime import Settings
from tests.test_discover_workflow import setup


@pytest.mark.parametrize(
    "advertised,expected", [(True, True), (False, False), ("true", False), (None, False)]
)
def test_capability_requires_explicit_backend_readiness(advertised: Any, expected: bool) -> None:
    class Backend:
        def call(self, *args: Any, **kwargs: Any) -> Any:
            if advertised is None:
                raise HTTPException(404, "Old backend has no capability route")
            return {"discover": advertised}

    app = create_app(
        Settings(service_token="fixture-token-at-least-32-characters"),
        store=Backend(),
        orchestrator=Backend(),
    )
    assert TestClient(app).get("/capabilities").json()["discover"] is expected


def test_discover_parent_history_links_to_owner_scoped_run(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path, empty=True)
    flow.execute(parent)
    versions = store.call(
        "GET", f"/ideas/{parent['idea_id']}/versions", params={"user_id": parent["user_id"]}
    )
    assert versions[0]["run_id"] == parent["run_id"]
    assert versions[0]["verdict"] is None
    with pytest.raises(HTTPException):
        store.call("GET", f"/ideas/{parent['idea_id']}/versions", params={"user_id": "other-student"})
