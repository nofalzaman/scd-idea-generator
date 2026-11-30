import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

from services.tools.fetch import Fetcher, ToolError
from services.tools.policy import SourceRequest
from shared.runtime import Settings, health_routes, internal_auth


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

    return app
