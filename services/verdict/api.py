import hashlib
import json
import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI

from services.verdict.engine import Engine, EngineConfig, apply_challenges, load_config
from shared.contracts import Verdict, VerdictInput
from shared.revisions import ChallengeEvaluation
from shared.runtime import Settings, health_routes, internal_auth


def create_app(settings: Settings | None = None, config: EngineConfig | None = None) -> FastAPI:
    settings = settings or Settings.from_env("verdict")
    config_path = os.environ.get("VERDICT_CONFIG")
    engine = Engine(config or load_config(Path(config_path) if config_path else None))
    app = FastAPI(title="M11 Deterministic verdict engine")
    health_routes(app, "M11", lambda: True)

    @app.get("/metadata", dependencies=[Depends(internal_auth(settings))])
    def metadata() -> dict[str, str]:
        encoded = json.dumps(engine.config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return {
            "engine": engine.config.version,
            "rubrics": engine.config.rubrics_version,
            "weights": engine.config.weights_version,
            "config_digest": hashlib.sha256(encoded.encode()).hexdigest(),
            "code_digest": hashlib.sha256(Path(__file__).with_name("engine.py").read_bytes()).hexdigest(),
        }

    def evaluated(value: VerdictInput) -> Verdict:
        result = engine.evaluate(value)
        ids = metadata()
        result.versions.update({k: ids[k] for k in ("config_digest", "code_digest")})
        return result

    @app.post("/challenge", dependencies=[Depends(internal_auth(settings))])
    def challenge(value: ChallengeEvaluation) -> dict[str, Any]:
        adjusted = apply_challenges(value.baseline, [o.model_dump(mode="json") for o in value.objections])
        return {
            "input": adjusted.model_dump(mode="json"),
            "verdict": evaluated(adjusted).model_dump(mode="json"),
        }

    @app.post("/verdict", response_model=Verdict, dependencies=[Depends(internal_auth(settings))])
    def verdict(value: VerdictInput) -> Verdict:
        return evaluated(value)

    @app.post("/whatif", dependencies=[Depends(internal_auth(settings))])
    def whatif(value: VerdictInput) -> list[dict[str, Any]]:
        return engine.evaluate(value).what_would_make_go

    return app
