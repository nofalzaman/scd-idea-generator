import json
import os
import threading
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException

from services.analyst.analysis import analyze
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth


def create_app(settings: Settings | None = None, kb: Service | None = None) -> FastAPI:
    settings = settings or Settings.from_env("analyst")
    kb = kb or ServiceClient(settings.urls["kb"], settings.service_token)
    path = Path(os.environ.get("ANALYST_CACHE_PATH", "data/runtime/analysis.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    cached: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    app = FastAPI(title="M7 Niche Analyst")

    def ready() -> bool:
        try:
            return bool(kb.call("GET", "/snapshot")["ready"])
        except HTTPException:
            return False

    health_routes(app, "analyst", ready)

    @app.get("/niches", dependencies=[Depends(internal_auth(settings))])
    def niches() -> dict[str, Any]:
        nonlocal cached
        with lock:
            snapshot = kb.call("GET", "/snapshot")
            if cached.get("snapshot") == snapshot.get("snapshot") and cached:
                return {**cached, "cache_hit": True}
            if not snapshot["ready"]:
                raise HTTPException(503, "Knowledge base is not ready")
            cached = analyze(kb.call("GET", "/analysis-input"))
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(cached), encoding="utf-8")
            temporary.replace(path)
            return {**cached, "cache_hit": False}

    return app
