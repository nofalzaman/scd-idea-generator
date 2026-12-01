"""Internal M13 routes. M1 must authenticate the owner before proxying these routes."""

from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.agentops.records import TraceRecord, UserIdentifier
from services.agentops.repository import TraceStore, metrics
from shared.revisions import RunIdentifier
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth


def create_app(settings: Settings | None = None, store: Service | None = None) -> FastAPI:
    settings = settings or Settings.from_env("agentops")
    store = store or ServiceClient(settings.urls["store"], settings.service_token)
    traces = TraceStore(settings.database_url)
    app = FastAPI(title="M13 AgenticOps")
    app.state.traces = traces

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Any, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {"detail": [{k: item[k] for k in ("loc", "msg", "type")} for item in error.errors()]},
            status_code=422,
        )

    def ready() -> bool:
        try:
            return traces.ready() and store.call("GET", "/ready")["status"] == "ready"
        except (HTTPException, KeyError, TypeError):
            return False

    health_routes(app, "M13", ready)
    router = APIRouter(dependencies=[Depends(internal_auth(settings))])

    @router.post("/trace", response_model=TraceRecord)
    def append(value: TraceRecord) -> TraceRecord:
        store.call("GET", f"/runs/{value.run_id}", params={"user_id": value.user_id})
        return traces.append(value)

    @router.get("/runs/{run_id}/trace")
    def trace(
        run_id: RunIdentifier,
        user_id: UserIdentifier,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=100),
    ) -> dict[str, Any]:
        store.call("GET", f"/runs/{run_id}", params={"user_id": user_id})
        return traces.page(user_id, run_id, after, limit)

    @router.get("/metrics")
    def observations(user_id: UserIdentifier) -> dict[str, Any]:
        store.call("GET", f"/profiles/{user_id}")
        rows, truncated = traces.observations(user_id)
        return metrics(rows, truncated)

    app.include_router(router)
    return app
