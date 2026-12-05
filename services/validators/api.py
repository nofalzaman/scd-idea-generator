import hashlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import ValidationError

from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth
from shared.scoring import ROLES, ScoreReply, ScoreRequest, abstain, validate_scores


class Validators:
    def __init__(self, scorer: Service):
        self.scorer = scorer

    def one(self, request: ScoreRequest) -> ScoreReply:
        try:
            # Only this explicit pre-generation denial is safe to retry. Never
            # retry an ambiguous timeout, failed provider call or invalid reply.
            for delay in (2, 4, 8, 16, None):
                try:
                    raw = self.scorer.call("POST", "/score", request.model_dump(mode="json"))
                    break
                except HTTPException as error:
                    if (
                        error.status_code != 429
                        or delay is None
                        or error.detail != "Local scoring capacity reached; retry this run later"
                    ):
                        raise
                    time.sleep(delay)
            result = ScoreReply.model_validate(raw)
            validate_scores(request, result.scores)
            return result
        except (HTTPException, ValueError, ValidationError):
            return ScoreReply(
                scores=abstain(request, "Scorer unavailable or returned invalid evidence references"),
                attempts=0,
                fallback="unavailable",
                error="Scorer failed closed",
            )

    def execute(self, value: ScoreRequest) -> dict[str, Any]:
        replies = {}
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="scoring-agent") as pool:
            futures = {pool.submit(self.one, value.model_copy(update={"role": role})): role for role in ROLES}
            for future in as_completed(futures):
                replies[futures[future]] = future.result()
        return {
            "scores": [s.model_dump(mode="json") for role in ROLES for s in replies[role].scores],
            "agents": {role: replies[role].model_dump(mode="json") for role in ROLES},
            "tokens_in": sum(r.tokens_in for r in replies.values()),
            "tokens_out": sum(r.tokens_out for r in replies.values()),
            "cost_usd": sum(r.cost_usd for r in replies.values())
            if all(r.cost_measured for r in replies.values())
            else None,
            "cost_measured": all(r.cost_measured for r in replies.values()),
        }


def create_app(settings: Settings | None = None, scorer: Service | None = None) -> FastAPI:
    settings = settings or Settings.from_env("validators")
    scorer = scorer or ServiceClient(settings.urls["scorer"], settings.service_token, timeout=340)
    agents = Validators(scorer)
    app = FastAPI(title="M9 parallel validation agents")

    def ready() -> bool:
        try:
            return bool(scorer.call("GET", "/ready")["status"] == "ready")
        except HTTPException:
            return False

    health_routes(app, "M9", ready)

    @app.get("/metadata", dependencies=[Depends(internal_auth(settings))])
    def metadata() -> dict[str, Any]:
        return {
            "scorer": scorer.call("GET", "/metadata"),
            "validators_digest": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        }

    @app.post("/validate", dependencies=[Depends(internal_auth(settings))])
    def validate(value: ScoreRequest) -> dict[str, Any]:
        return agents.execute(value)

    return app
