from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Query

from services.store.database import Database
from services.store.repository import Repository
from services.store.service import Accounts
from shared.application import Credentials, EventInput, RunCreate, RunUpdate, SessionToken
from shared.contracts import Profile, ProfileInput
from shared.runtime import Settings, health_routes, internal_auth


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env("store")
    database = Database(settings.database_url)
    database.migrate()
    repository = Repository(database)
    accounts = Accounts(repository)
    app = FastAPI(title="M2 Profile, session and application store")
    app.state.repository = repository
    app.state.database = database
    health_routes(app, "M2", database.ready)
    router = APIRouter(dependencies=[Depends(internal_auth(settings))])

    @router.post("/auth/register", status_code=201)
    def register(value: Credentials) -> dict[str, Any]:
        return accounts.register(value)

    @router.post("/auth/login")
    def login(value: Credentials) -> dict[str, Any]:
        return accounts.login(value)

    @router.post("/auth/session")
    def session(value: SessionToken) -> dict[str, str]:
        return repository.authenticate(value.token)

    @router.post("/auth/logout")
    def logout(value: SessionToken) -> dict[str, bool]:
        repository.logout(value.token)
        return {"ok": True}

    @router.get("/profiles/{user_id}", response_model=Profile)
    def profile(user_id: str) -> Profile:
        return repository.profile(user_id)

    @router.put("/profiles/{user_id}", response_model=Profile)
    def save_profile(user_id: str, value: ProfileInput) -> Profile:
        return repository.save_profile(user_id, value)

    @router.post("/runs", status_code=201)
    def create_run(value: RunCreate) -> dict[str, Any]:
        return repository.create_run(value)

    @router.get("/runs/{run_id}")
    def run(run_id: str, user_id: str) -> dict[str, Any]:
        return repository.run(user_id, run_id)

    @router.put("/runs/{run_id}")
    def update_run(run_id: str, user_id: str, value: RunUpdate) -> dict[str, Any]:
        return repository.update_run(user_id, run_id, value)

    @router.post("/runs/{run_id}/events")
    def append_event(run_id: str, user_id: str, value: EventInput) -> dict[str, Any]:
        return repository.append_event(user_id, run_id, value.model_dump()).model_dump(mode="json")

    @router.get("/runs/{run_id}/events")
    def events(run_id: str, user_id: str, after: int = Query(default=0, ge=0)) -> list[dict[str, Any]]:
        return repository.events(user_id, run_id, after)

    @router.get("/runs/{run_id}/evaluation")
    def evaluation(run_id: str, user_id: str) -> dict[str, Any]:
        return repository.evaluation(user_id, run_id)

    @router.get("/ideas")
    def ideas(user_id: str) -> list[dict[str, Any]]:
        return repository.ideas(user_id)

    @router.get("/ideas/{idea_id}/versions")
    def versions(idea_id: str, user_id: str) -> list[dict[str, Any]]:
        return repository.versions(user_id, idea_id)

    app.include_router(router)
    return app
