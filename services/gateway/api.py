import hashlib
import json
import time
from collections.abc import Iterator
from typing import Annotated, Any

import redis
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from services.gateway.limits import Limiter
from shared.application import (
    TERMINAL,
    ApprovalInput,
    ClarificationInput,
    Credentials,
    RunSnapshot,
    StartRunReply,
)
from shared.contracts import IdeaInput, Profile, ProfileInput
from shared.revisions import ChallengeInput, RunIdentifier, WhatIfInput
from shared.runtime import Service, ServiceClient, Settings, health_routes

COOKIE = "idea_session"


def create_app(
    settings: Settings | None = None,
    store: Service | None = None,
    orchestrator: Service | None = None,
    agentops: Service | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env("gateway")
    store = store or ServiceClient(settings.urls["store"], settings.service_token)
    orchestrator = orchestrator or ServiceClient(settings.urls["orchestrator"], settings.service_token)
    agentops = agentops or ServiceClient(
        settings.urls.get("agentops", "http://agentops:8000"), settings.service_token
    )
    app = FastAPI(title="Idea Generator: public gateway")
    limiter = Limiter(settings.redis_url)
    app.state.limiter = limiter

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # Do not echo submitted passwords/tokens in validation-error payloads.
        return JSONResponse(
            {"detail": [{k: item[k] for k in ("loc", "msg", "type")} for item in error.errors()]},
            status_code=422,
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "Last-Event-ID", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            same_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin not in (*settings.allowed_origins, same_origin):
                return JSONResponse({"detail": "Origin is not allowed"}, status_code=403)
        if request.url.path not in ("/health", "/ready"):
            # Rate identities hash the opaque cookie; never store or log the session token.
            ip = request.client.host if request.client else "unknown"
            authentication = request.url.path.startswith("/auth/")
            identity = hashlib.sha256(
                (ip if authentication else request.cookies.get(COOKIE, ip)).encode()
            ).hexdigest()
            ip_key = hashlib.sha256(ip.encode()).hexdigest()
            limit = 20 if authentication else 120
            try:
                if not await run_in_threadpool(limiter.allow, f"ip:{ip_key}", 600):
                    return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
                if not await run_in_threadpool(
                    limiter.allow, f"{request.url.path.split('/')[1]}:{identity}", limit
                ):
                    return JSONResponse(
                        {"detail": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"}
                    )
            except redis.RedisError:
                return JSONResponse({"detail": "Rate-limit service unavailable"}, status_code=503)
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def ready() -> bool:
        try:
            return (
                limiter.ready()
                and store.call("GET", "/ready")["status"] == "ready"
                and orchestrator.call("GET", "/ready")["status"] == "ready"
            )
        except HTTPException:
            return False

    health_routes(app, "M1", ready)

    @app.get("/capabilities")
    def capabilities() -> dict[str, Any]:
        discover = False
        if settings.mode == "real":
            try:
                discover = orchestrator.call("GET", "/capabilities").get("discover") is True
            except HTTPException:
                pass  # A rolling upgrade or unavailable backend must not enable a dead action.
        return {"mode": settings.mode, "discover": discover}

    def user(request: Request) -> dict[str, str]:
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(401, "Log in first")
        result: dict[str, str] = store.call("POST", "/auth/session", {"token": token})
        return result

    def authenticate(value: Credentials, response: Response, path: str) -> dict[str, Any]:
        result = store.call("POST", path, value.model_dump())
        response.set_cookie(
            COOKIE,
            result["token"],
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            max_age=86400,
            path="/",
        )
        return {"user": result["user"]}

    @app.post("/auth/register", status_code=201)
    def register(value: Credentials, response: Response) -> dict[str, Any]:
        return authenticate(value, response, "/auth/register")

    @app.post("/auth/login")
    def login(value: Credentials, response: Response) -> dict[str, Any]:
        return authenticate(value, response, "/auth/login")

    @app.get("/auth/me")
    def me(current: Annotated[dict[str, str], Depends(user)]) -> dict[str, str]:
        return current

    @app.post("/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        if request.cookies.get(COOKIE):
            store.call("POST", "/auth/logout", {"token": request.cookies[COOKIE]})
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    @app.get("/profile", response_model=Profile)
    def profile(current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("GET", f"/profiles/{current['id']}")

    @app.put("/profile", response_model=Profile)
    def save_profile(value: ProfileInput, current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("PUT", f"/profiles/{current['id']}", value.model_dump(mode="json"))

    def start(kind: str, value: IdeaInput, current: dict[str, str], request: Request) -> Any:
        snapshot = store.call("GET", f"/profiles/{current['id']}")
        return orchestrator.call(
            "POST",
            f"/{kind}",
            {
                "user_id": current["id"],
                "profile": snapshot,
                "idea": value.model_dump(mode="json"),
                "kind": kind,
                "request_id": request.headers.get("idempotency-key"),
            },
        )

    @app.post("/validate", status_code=202, response_model=StartRunReply)
    def validate(
        value: IdeaInput, request: Request, current: Annotated[dict[str, str], Depends(user)]
    ) -> Any:
        return start("validate", value, current, request)

    @app.post("/discover", status_code=202, response_model=StartRunReply)
    def discover(
        value: IdeaInput, request: Request, current: Annotated[dict[str, str], Depends(user)]
    ) -> Any:
        return start("discover", value, current, request)

    @app.get("/runs/{run_id}", response_model=RunSnapshot)
    def run(run_id: str, current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("GET", f"/runs/{run_id}", params={"user_id": current["id"]})

    def decision(run_id: str, action: str, body: dict[str, Any], current: dict[str, str]) -> Any:
        # Check ownership before forwarding any decision; never accept a browser-supplied owner.
        store.call("GET", f"/runs/{run_id}", params={"user_id": current["id"]})
        return orchestrator.call("POST", f"/runs/{run_id}/{action}", {**body, "user_id": current["id"]})

    @app.post("/runs/{run_id}/answer", status_code=202)
    def answer(
        run_id: str, value: ClarificationInput, current: Annotated[dict[str, str], Depends(user)]
    ) -> Any:
        return decision(run_id, "answer", value.model_dump(exclude_none=True), current)

    @app.post("/runs/{run_id}/approve", status_code=202)
    def approve(run_id: str, value: ApprovalInput, current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return decision(run_id, "approve", value.model_dump(), current)

    @app.get("/runs/{run_id}/events")
    def events(
        run_id: str, request: Request, current: Annotated[dict[str, str], Depends(user)]
    ) -> StreamingResponse:
        store.call("GET", f"/runs/{run_id}", params={"user_id": current["id"]})
        try:
            sequence = max(0, int(request.headers.get("last-event-id", "0")))
        except ValueError as error:
            raise HTTPException(400, "Last-Event-ID must be a nonnegative integer") from error

        def stream() -> Iterator[str]:
            nonlocal sequence
            started = time.monotonic()
            while time.monotonic() - started < 900:
                rows = store.call(
                    "GET", f"/runs/{run_id}/events", params={"user_id": current["id"], "after": sequence}
                )
                for row in rows:
                    sequence = row["sequence"]
                    yield f"id: {sequence}\nevent: {row['kind']}\ndata: {json.dumps(row)}\n\n"
                state = store.call("GET", f"/runs/{run_id}", params={"user_id": current["id"]})
                if state["status"] in TERMINAL and not rows:
                    yield f"event: close\ndata: {json.dumps({'status': state['status']})}\n\n"
                    return
                if not rows:
                    yield ": heartbeat\n\n"
                time.sleep(0.3)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get("/runs/{run_id}/trace")
    def trace(
        run_id: RunIdentifier,
        current: Annotated[dict[str, str], Depends(user)],
        after: int = Query(default=0, ge=0),
    ) -> Any:
        store.call("GET", f"/runs/{run_id}", params={"user_id": current["id"]})
        return agentops.call(
            "GET", f"/runs/{run_id}/trace", params={"user_id": current["id"], "after": after}
        )

    @app.get("/metrics")
    def agent_metrics(current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return agentops.call("GET", "/metrics", params={"user_id": current["id"]})

    @app.get("/runs/{run_id}/evaluation")
    def evaluation(run_id: str, current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("GET", f"/runs/{run_id}/evaluation", params={"user_id": current["id"]})

    def revise(
        idea_id: str,
        action: str,
        value: WhatIfInput | ChallengeInput,
        request: Request,
        current: dict[str, str],
    ) -> Any:
        base = store.call("GET", f"/runs/{value.base_run_id}", params={"user_id": current["id"]})
        if base["idea_id"] != idea_id or base["status"] != "SUCCEEDED" or not base["result"]:
            raise HTTPException(409, "Select a completed Validate version of this idea")
        origin: dict[str, Any] = {"action": action, "base_run_id": value.base_run_id}
        if isinstance(value, WhatIfInput):
            idea = value.idea.model_dump(mode="json")
            profile = store.call("GET", f"/profiles/{current['id']}")
        else:
            recorded = store.call(
                "GET", f"/runs/{value.base_run_id}/evaluation", params={"user_id": current["id"]}
            )
            idea = recorded["idea"]
            profile = base["input"]["profile"]
            origin["challenge"] = value.model_dump(mode="json", exclude={"base_run_id"})
        return orchestrator.call(
            "POST",
            "/validate",
            {
                "user_id": current["id"],
                "profile": profile,
                "idea": idea,
                "kind": "validate",
                "idea_id": idea_id,
                "origin": origin,
                "request_id": request.headers.get("idempotency-key"),
            },
        )

    @app.post("/ideas/{idea_id}/whatif", status_code=202, response_model=StartRunReply)
    def whatif(
        idea_id: str, value: WhatIfInput, request: Request, current: Annotated[dict[str, str], Depends(user)]
    ) -> Any:
        return revise(idea_id, "whatif", value, request, current)

    @app.post("/ideas/{idea_id}/challenge", status_code=202, response_model=StartRunReply)
    def challenge(
        idea_id: str,
        value: ChallengeInput,
        request: Request,
        current: Annotated[dict[str, str], Depends(user)],
    ) -> Any:
        return revise(idea_id, "challenge", value, request, current)

    @app.get("/compare")
    def compare(
        left: Annotated[str, Query(pattern=r"^run_[0-9a-f]{32,64}$")],
        right: Annotated[str, Query(pattern=r"^run_[0-9a-f]{32,64}$")],
        current: Annotated[dict[str, str], Depends(user)],
    ) -> Any:
        # Bind both reads to the authenticated owner before returning either result.
        return {
            "left": store.call("GET", f"/runs/{left}", params={"user_id": current["id"]}),
            "right": store.call("GET", f"/runs/{right}", params={"user_id": current["id"]}),
        }

    @app.get("/ideas")
    def ideas(current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("GET", "/ideas", params={"user_id": current["id"]})

    @app.get("/ideas/{idea_id}/versions")
    def versions(idea_id: str, current: Annotated[dict[str, str], Depends(user)]) -> Any:
        return store.call("GET", f"/ideas/{idea_id}/versions", params={"user_id": current["id"]})

    app.state.store = store
    app.state.orchestrator = orchestrator
    return app
