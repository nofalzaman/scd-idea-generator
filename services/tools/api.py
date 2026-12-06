import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

from services.tools.budget import BudgetDenied, BudgetUnavailable, load_policy, reserve
from services.tools.fetch import Fetcher, ToolError
from services.tools.gemini import identity as gemini_identity
from services.tools.gemini import score as gemini_score
from services.tools.policy import SourceRequest
from shared.runtime import Settings, health_routes, internal_auth
from shared.scoring import ScoreReply, ScoreRequest


def create_app(settings: Settings | None = None, fetcher: Fetcher | None = None) -> FastAPI:
    settings = settings or Settings.from_env("tools")
    fetcher = fetcher or Fetcher(Path(os.environ.get("TOOL_STATE_PATH", "data/runtime/tools.sqlite")))
    app = FastAPI(title="M5 Public Tool Layer")

    def ready() -> bool:
        try:
            fetcher.cached("__readiness__")
            return True
        except sqlite3.Error:
            return False

    health_routes(app, "tools", ready)

    @app.post("/fetch", dependencies=[Depends(internal_auth(settings))])
    def fetch(request: SourceRequest) -> dict[str, Any]:
        try:
            return fetcher.fetch(request)
        except ToolError as exc:
            raise HTTPException(
                429 if exc.retry_after else 502,
                str(exc),
                headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None,
            ) from exc

    @app.get("/score-hosted/metadata", dependencies=[Depends(internal_auth(settings))])
    def hosted_metadata() -> dict[str, str]:
        return gemini_identity(os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))

    @app.post("/score-hosted", response_model=ScoreReply, dependencies=[Depends(internal_auth(settings))])
    def hosted(value: ScoreRequest) -> ScoreReply:
        key = os.environ.get("GEMINI_API_KEY", "")
        if not key:
            raise HTTPException(503, "Hosted provider is not configured")
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        try:
            now = datetime.now(UTC)
            policy = load_policy(
                Path(os.environ.get("HOSTED_BUDGET_POLICY", "config/hosted-budget.json")), model, now
            )
            receipt = reserve(fetcher.path, policy, value, settings.service_token, now)
        except BudgetUnavailable as error:
            raise HTTPException(503, str(error)) from None
        except BudgetDenied as error:
            raise HTTPException(429, str(error)) from None
        # Never release a reservation on ambiguous provider failure or retry.
        result = gemini_score(value, key, model, max_input_tokens=policy.model_max_input_tokens)
        return result.model_copy(
            update={
                "scores": [
                    score.model_copy(update={"features": {**score.features, "hosted_budget": receipt}})
                    for score in result.scores
                ]
            }
        )

    return app
