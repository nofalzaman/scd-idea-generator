import json
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import Field

from services.orchestrator.cache import RedisCache
from services.orchestrator.challenge import ChallengeWorkflow
from services.orchestrator.discover import DiscoverWorkflow
from services.orchestrator.real import ValidateWorkflow
from shared.application import RunCreate
from shared.contracts import Contract, Verdict, VerdictInput
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


class ResumeRequest(Contract):
    user_id: str
    target_customer: str | None = Field(default=None, min_length=2, max_length=400)
    estimated_hours: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    approved: bool | None = None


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
    settings: Settings | None = None,
    store: Service | None = None,
    verdict: Service | None = None,
    kb: Service | None = None,
    validators: Service | None = None,
    ideation: Service | None = None,
    critic: Service | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env("orchestrator")
    store = store or ServiceClient(settings.urls["store"], settings.service_token)
    verdict = verdict or ServiceClient(settings.urls["verdict"], settings.service_token)
    workflow = FixtureWorkflow(store, verdict)
    kb = kb or ServiceClient(settings.urls.get("kb", "http://kb:8000"), settings.service_token)
    validators = validators or ServiceClient(
        settings.urls.get("validators", "http://validators:8000"), settings.service_token, timeout=360
    )
    trace_url = os.environ.get("AGENTOPS_URL")
    trace_sink = ServiceClient(trace_url, settings.service_token, timeout=0.75) if trace_url else None
    real = ValidateWorkflow(
        store,
        verdict,
        kb,
        validators,
        token_budget=int(os.environ.get("RUN_TOKEN_BUDGET", "80000")),
        cache=RedisCache(settings.redis_url) if settings.redis_url else None,
        trace_sink=trace_sink,
        hosted_fallback=os.environ.get("GEMINI_FALLBACK_ENABLED") == "true",
    )
    ideation = ideation or ServiceClient(
        settings.urls.get("ideation", "http://ideation:8000"), settings.service_token, timeout=600
    )
    discover_flow = DiscoverWorkflow(real, ideation)
    critic = critic or ServiceClient(
        settings.urls.get("critic", "http://critic:8000"), settings.service_token, timeout=195
    )
    challenge_flow = ChallengeWorkflow(real, critic)
    app = FastAPI(title="M3 Orchestrator")

    def ready() -> bool:
        try:
            return bool(
                (
                    settings.mode == "fixture"
                    or (
                        kb.call("GET", "/ready")["status"] == "ready"
                        and validators.call("GET", "/ready")["status"] == "ready"
                    )
                )
                and store.call("GET", "/ready")["status"] == "ready"
                and verdict.call("GET", "/ready")["status"] == "ready"
            )
        except HTTPException:
            return False

    health_routes(app, "M3", ready)

    @app.get("/capabilities", dependencies=[Depends(internal_auth(settings))])
    def capabilities() -> dict[str, bool]:
        try:
            available = (
                settings.mode == "real" and ready() and ideation.call("GET", "/ready")["status"] == "ready"
            )
        except HTTPException:
            available = False
        return {"discover": bool(available)}

    @app.post("/validate", status_code=202, dependencies=[Depends(internal_auth(settings))])
    def validate(value: RunCreate, tasks: BackgroundTasks) -> dict[str, Any]:
        if settings.mode != "fixture" and not ready():
            raise HTTPException(503, "Real workflow dependencies are not ready; no fixture substituted")
        if value.kind != "validate":
            raise HTTPException(422, "Validate endpoint requires kind=validate")
        is_challenge = value.origin is not None and value.origin.action == "challenge"
        if value.origin and settings.mode == "fixture":
            raise HTTPException(409, "Revisions require real scoring inputs; no fixture substituted")
        if is_challenge and critic.call("GET", "/ready")["status"] != "ready":
            raise HTTPException(503, "Critic is not ready")
        run = store.call("POST", "/runs", value.model_dump(mode="json"))
        if run["status"] == "QUEUED":
            executor = challenge_flow if is_challenge else real
            tasks.add_task(workflow.execute if settings.mode == "fixture" else executor.execute, run)
        return {
            "run_id": run["run_id"],
            "idea_id": run["idea_id"],
            "status": run["status"],
            "mode": "fixture" if settings.mode == "fixture" else "real",
        }

    @app.post("/discover", status_code=202, dependencies=[Depends(internal_auth(settings))])
    def discover(value: RunCreate, tasks: BackgroundTasks) -> dict[str, Any]:
        if settings.mode == "fixture":
            raise HTTPException(409, "Discover requires real evidence; no fixture substituted")
        if value.kind != "discover":
            raise HTTPException(422, "Discover endpoint requires kind=discover")
        if not ready() or ideation.call("GET", "/ready")["status"] != "ready":
            raise HTTPException(503, "Discover dependencies are not ready")
        run = store.call("POST", "/runs", value.model_dump(mode="json"))
        if run["status"] == "QUEUED":
            tasks.add_task(discover_flow.execute, run)
        return {"run_id": run["run_id"], "idea_id": run["idea_id"], "status": run["status"], "mode": "real"}

    def resume(run_id: str, value: ResumeRequest, kind: str, tasks: BackgroundTasks) -> dict[str, Any]:
        if settings.mode == "fixture":
            raise HTTPException(409, "Fixture runs do not pause for real decisions")
        run = store.call("GET", f"/runs/{run_id}", params={"user_id": value.user_id})
        if run["status"] != "WAITING_" + kind.upper():
            raise HTTPException(409, "This run is not waiting for that decision")
        if kind == "approval" and value.approved is None:
            raise HTTPException(422, "Approve or decline explicitly")
        if kind == "clarification":
            for field in run["pending"]["fields"]:
                if getattr(value, field) is None:
                    raise HTTPException(422, f"Answer the required field: {field}")
        executor = (
            discover_flow
            if run["input"]["kind"] == "discover"
            else challenge_flow
            if (run["input"].get("origin") or {}).get("action") == "challenge"
            else real
        )
        tasks.add_task(executor.execute, run, value.model_dump(exclude_none=True))
        return {"run_id": run_id, "status": run["status"], "mode": "real"}

    @app.post("/runs/{run_id}/answer", status_code=202, dependencies=[Depends(internal_auth(settings))])
    def answer(run_id: str, value: ResumeRequest, tasks: BackgroundTasks) -> dict[str, Any]:
        return resume(run_id, value, "clarification", tasks)

    @app.post("/runs/{run_id}/approve", status_code=202, dependencies=[Depends(internal_auth(settings))])
    def approve(run_id: str, value: ResumeRequest, tasks: BackgroundTasks) -> dict[str, Any]:
        return resume(run_id, value, "approval", tasks)

    return app
