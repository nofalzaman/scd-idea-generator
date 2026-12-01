import hashlib
import os
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from services.kb.embedding import DEFAULT_PATH, LocalEmbedding
from services.kb.index import Index
from shared.contracts import Contract, IdeaCard
from shared.runtime import Settings, health_routes, internal_auth


class Ingest(Contract):
    cards: list[IdeaCard] = Field(min_length=1, max_length=5000)


class Search(Contract):
    question: str = Field(min_length=2, max_length=4000)
    limit: int = Field(default=5, ge=1, le=30)
    source: str | None = Field(default=None, max_length=80)
    tag: str | None = Field(default=None, max_length=120)
    max_age_days: int | None = Field(default=None, ge=0, le=36500)
    published_after: date | None = None
    published_before: date | None = None
    niche: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def ordered_dates(self) -> "Search":
        if self.published_after and self.published_before and self.published_after > self.published_before:
            raise ValueError("Publication date range is reversed")
        return self


class Niche(Contract):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)
    card_ids: list[str] = Field(min_length=1, max_length=5000)


class NicheMap(Contract):
    snapshot: str = Field(min_length=64, max_length=64)
    version: str = Field(min_length=1, max_length=120)
    niches: list[Niche] = Field(min_length=1, max_length=100)


def create_app(settings: Settings | None = None, index: Index | None = None) -> FastAPI:
    settings = settings or Settings.from_env("kb")
    index = index or Index(
        settings.database_url, LocalEmbedding(Path(os.environ.get("EMBED_MODEL_DIR", str(DEFAULT_PATH))))
    )
    app = FastAPI(title="M6/M6i Knowledge Base")

    def ready() -> bool:
        try:
            snapshot = index.snapshot()
            return bool(snapshot["ready"] and snapshot.get("embedding") == index.embedder.version)
        except SQLAlchemyError:
            return False

    health_routes(app, "kb", ready)
    auth = Depends(internal_auth(settings))

    @app.post("/ingest", dependencies=[auth])
    def ingest(request: Ingest) -> dict[str, Any]:
        try:
            return index.ingest(request.cards)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/search", dependencies=[auth])
    def search(request: Search) -> dict[str, Any]:
        try:
            return index.search(**request.model_dump())
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.get("/snapshot", dependencies=[auth])
    def snapshot() -> dict[str, Any]:
        files = sorted(Path(__file__).parent.glob("*.py"))
        return {
            **index.snapshot(),
            "retrieval_digest": hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest(),
        }

    @app.get("/analysis-input", dependencies=[auth])
    def analysis_input() -> dict[str, Any]:
        try:
            return index.analysis_input()
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/niches", dependencies=[auth])
    def niches(request: NicheMap) -> dict[str, Any]:
        try:
            return index.assign_niches(request.model_dump())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    return app
