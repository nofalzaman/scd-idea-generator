import json
import logging
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException

from shared.application import RunCreate
from shared.contracts import Verdict, VerdictInput
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


class FixtureWorkflow:
    """A contract/deployment check, not real idea validation or a model evaluation."""

    def __init__(self, store: Service, verdict: Service):
        self.store = store
        self.verdict = verdict

    def execute(self, run: dict[str, Any]) -> None:
        run_id = run["run_id"]
        params = {"user_id": run["user_id"]}
        path = f"/runs/{run_id}"
        try:
            self.store.call("PUT", path, {"status": "RUNNING", "expected_status": "QUEUED"}, params)
        except HTTPException as error:
            if error.status_code == 409:
                return  # A duplicate start already claimed this persisted run.
            raise
        try:
            self.store.call(
                "POST",
                path + "/events",
                {
                    "kind": "state",
                    "agent": "orchestrator",
                    "message": "Fixture contract workflow started",
                    "data": {
                        "synthetic": True,
                        "mode": "fixture",
                        "profile_version": run["input"]["profile"]["version"],
                    },
                },
                params,
            )
            fixture = json.loads((ROOT / "data/fixtures/worked-example.json").read_text(encoding="utf-8"))
            fixture.update(
                idea_id=run["idea_id"], version=run["version"], run_id=run_id, profile=run["input"]["profile"]
            )
            value = VerdictInput.model_validate(fixture)
            result = Verdict.model_validate(
                self.verdict.call("POST", "/verdict", value.model_dump(mode="json"))
            )
            self.store.call(
                "POST",
                path + "/events",
                {
                    "kind": "agent",
                    "agent": "verdict-engine",
                    "message": "Deterministic rules evaluated synthetic worked-example evidence",
                    "data": {"engine": result.versions["engine"], "synthetic": True},
                },
                params,
            )
            self.store.call(
                "PUT",
                path,
                {
                    "status": "SUCCEEDED",
                    "expected_status": "RUNNING",
                    "result": result.model_dump(mode="json"),
                },
                params,
            )
            self.store.call(
                "POST",
                path + "/events",
                {
                    "kind": "result",
                    "agent": "orchestrator",
                    "message": "Synthetic contract result ready; this is not real idea evidence",
                    "data": {"verdict": result.verdict, "score": result.score, "synthetic": True},
                },
                params,
            )
        except Exception as error:
            logger.error("Fixture run %s failed: %s", run_id, type(error).__name__)
            try:
                self.store.call(
                    "PUT",
                    path,
                    {
                        "status": "FAILED",
                        "expected_status": "RUNNING",
                        "error": "Fixture execution failed; no result was fabricated",
                    },
                    params,
                )
            except Exception:
                logger.error("Unable to persist failure for run %s", run_id)


def create_app(
    settings: Settings | None = None, store: Service | None = None, verdict: Service | None = None
) -> FastAPI:
    settings = settings or Settings.from_env("orchestrator")
    store = store or ServiceClient(settings.urls["store"], settings.service_token)
    verdict = verdict or ServiceClient(settings.urls["verdict"], settings.service_token)
    workflow = FixtureWorkflow(store, verdict)
    app = FastAPI(title="M3 Orchestrator")

    def ready() -> bool:
        try:
            return (
                settings.mode == "fixture"
                and store.call("GET", "/ready")["status"] == "ready"
                and verdict.call("GET", "/ready")["status"] == "ready"
            )
        except HTTPException:
            return False

    health_routes(app, "M3", ready)

    @app.post("/validate", status_code=202, dependencies=[Depends(internal_auth(settings))])
    def validate(value: RunCreate, tasks: BackgroundTasks) -> dict[str, Any]:
        if settings.mode != "fixture":
            raise HTTPException(503, "Real evidence workflows are not configured; no fixture substituted")
        if value.kind != "validate":
            raise HTTPException(422, "Validate endpoint requires kind=validate")
        run = store.call("POST", "/runs", value.model_dump(mode="json"))
        if run["status"] == "QUEUED":
            tasks.add_task(workflow.execute, run)
        return {
            "run_id": run["run_id"],
            "idea_id": run["idea_id"],
            "status": run["status"],
            "mode": "fixture",
        }

    return app
