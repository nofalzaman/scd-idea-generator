from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.orchestrator.api import create_app
from shared.runtime import Settings
from tests.test_application import TOKEN


@pytest.mark.parametrize(
    "available,mode,expected", [(True, "real", True), (False, "real", False), (True, "fixture", False)]
)
def test_discovery_capability_requires_authenticated_ready_dependencies(
    available: bool, mode: str, expected: bool
) -> None:
    class Ready:
        def __init__(self, up: bool = True):
            self.up = up

        def call(self, *args: Any, **kwargs: Any) -> Any:
            if not self.up:
                raise HTTPException(503, "Unavailable")
            return {"status": "ready"}

    app = create_app(
        Settings(service_token=TOKEN, mode=mode),
        store=Ready(),
        verdict=Ready(),
        kb=Ready(),
        validators=Ready(),
        ideation=Ready(available),
    )
    client = TestClient(app)
    assert client.get("/capabilities").status_code == 401
    assert client.get("/capabilities", headers={"X-Service-Token": TOKEN}).json() == {"discover": expected}


def test_discovery_modules_have_only_internal_service_egress_and_hardened_containers() -> None:
    documents = list(
        yaml.safe_load_all((Path(__file__).parents[1] / "k8s/discovery.yaml").read_text(encoding="utf-8"))
    )
    for name in ("ideation", "critic"):
        deployment = next(d for d in documents if d["kind"] == "Deployment" and d["metadata"]["name"] == name)
        spec = deployment["spec"]["template"]["spec"]
        assert spec["automountServiceAccountToken"] is False
        container = spec["containers"][0]
        assert container["securityContext"]["readOnlyRootFilesystem"] is True
        assert container["securityContext"]["allowPrivilegeEscalation"] is False
        policies = [
            d
            for d in documents
            if d["kind"] == "NetworkPolicy" and d["spec"]["podSelector"]["matchLabels"]["app"] == name
        ]
        peers = [
            peer for p in policies for rule in p["spec"].get("egress", []) for peer in rule.get("to", [])
        ]
        assert peers and all("podSelector" in peer and "ipBlock" not in peer for peer in peers)
        targets = {peer["podSelector"]["matchLabels"]["app"] for peer in peers}
        assert targets == ({"scorer", "critic"} if name == "ideation" else {"scorer"})
