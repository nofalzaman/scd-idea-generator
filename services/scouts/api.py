import argparse
import hashlib
import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field

from services.scouts.collect import collect
from shared.contracts import Contract, IdeaCard
from shared.runtime import ServiceClient, Settings, health_routes, internal_auth


class CollectRequest(Contract):
    github_pages: int = Field(default=4, ge=1, le=5)
    hn_items: int = Field(default=120, ge=0, le=500)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env("scouts")
    root = Path(os.environ.get("SCOUT_DATA_PATH", "data/runtime/scouts"))
    root.mkdir(parents=True, exist_ok=True)
    corpus = root / "public-cards.jsonl"
    lock = threading.Lock()
    tools = ServiceClient(settings.urls["tools"], settings.service_token)
    app = FastAPI(title="M4 Public Scouts")
    auth = Depends(internal_auth(settings))

    def ready() -> bool:
        try:
            return bool(tools.call("GET", "/ready")["status"] == "ready")
        except HTTPException:
            return False

    health_routes(app, "scouts", ready)
    for pending in root.glob("job-*.json"):
        value = json.loads(pending.read_text(encoding="utf-8"))
        if value["status"] == "RUNNING":
            value["status"] = "INTERRUPTED"
            pending.write_text(json.dumps(value), encoding="utf-8")

    def save_job(path: Path, value: dict[str, Any]) -> None:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value), encoding="utf-8")
        temporary.replace(path)

    def run(identifier: str, request: CollectRequest) -> None:
        path = root / f"job-{identifier}.json"
        result: dict[str, Any] = {"job_id": identifier, "status": "RUNNING"}
        try:
            # Only configured M5 URL and server-controlled data paths enter the worker.
            collect(
                argparse.Namespace(
                    tool_url=settings.urls["tools"],
                    token=settings.service_token,
                    output=corpus,
                    github_pages=request.github_pages,
                    hn_items=request.hn_items,
                )
            )
            result["status"] = "SUCCEEDED"
            result["snapshot"] = json.loads(corpus.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        except Exception as exc:
            result.update(
                status="TIMED_OUT" if isinstance(exc, TimeoutError) else "FAILED", reason=type(exc).__name__
            )
        finally:
            result["finished_at"] = datetime.now(UTC).isoformat()
            try:
                save_job(path, result)
            finally:
                lock.release()

    @app.post("/collect", dependencies=[auth], status_code=202)
    def start(request: CollectRequest) -> dict[str, str]:
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "A collection is already running")
        identifier = uuid.uuid4().hex
        save_job(root / f"job-{identifier}.json", {"job_id": identifier, "status": "RUNNING"})
        threading.Thread(target=run, args=(identifier, request), daemon=True).start()
        return {"job_id": identifier, "status": "RUNNING"}

    @app.get("/jobs/{identifier}", dependencies=[auth])
    def job(identifier: str) -> dict[str, Any]:
        if len(identifier) != 32 or any(c not in "0123456789abcdef" for c in identifier):
            raise HTTPException(404, "Collection not found")
        path = root / f"job-{identifier}.json"
        if not path.exists():
            raise HTTPException(404, "Collection not found")
        result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return result

    @app.get("/snapshot", dependencies=[auth])
    def snapshot() -> dict[str, Any]:
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "A source collection is in progress")
        try:
            manifest_path = corpus.with_suffix(".manifest.json")
            if not corpus.exists() or not manifest_path.exists():
                raise HTTPException(503, "No completed source snapshot")
            raw = corpus.read_bytes()
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
                raise HTTPException(503, "Source snapshot digest does not match")
            return {
                "manifest": manifest,
                "cards": [
                    IdeaCard.model_validate_json(line).model_dump(mode="json")
                    for line in raw.decode("utf-8").splitlines()
                ],
            }

        finally:
            lock.release()

    return app
