"""Short-lived Redis acceleration. Missing identity/cache never supplies evidence or a verdict."""

import hashlib
import json
from typing import Any, Protocol

import redis
from fastapi import HTTPException

from shared.cache import cache_key
from shared.contracts import Profile
from shared.runtime import Service


class Cache(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def put(self, key: str, value: dict[str, Any], ttl: int) -> None: ...


class RedisCache:
    def __init__(self, url: str):
        self.client = redis.Redis.from_url(
            url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5
        )

    def get(self, key: str) -> dict[str, Any] | None:
        try:
            raw = self.client.get(key)
            value = json.loads(raw) if isinstance(raw, str) else None
            return value if isinstance(value, dict) else None
        except (redis.RedisError, ValueError, TypeError):
            return None

    def put(self, key: str, value: dict[str, Any], ttl: int) -> None:
        try:
            self.client.setex(key, ttl, json.dumps(value, sort_keys=True, allow_nan=False))
        except (redis.RedisError, ValueError, TypeError):
            pass


def identity(kb: Service, validators: Service, verdict: Service) -> dict[str, Any] | None:
    try:
        snapshot = kb.call("GET", "/snapshot")
        scores = validators.call("GET", "/metadata")
        policy = verdict.call("GET", "/metadata")
        if not snapshot["ready"] or not snapshot["snapshot"] or not snapshot["retrieval_digest"]:
            return None
        for field in ("model_digest", "rubrics_digest", "prompt_digest"):
            if not scores["scorer"][field]:
                return None
        if not scores["validators_digest"] or not policy["config_digest"] or not policy["code_digest"]:
            return None
        return {"kb": snapshot, "scores": scores, "policy": policy}
    except (HTTPException, KeyError, TypeError, ValueError):
        return None


def key(kind: str, payload: dict[str, Any], profile: Profile, metadata: dict[str, Any]) -> str:
    # Hash canonical input before the common text normalizer so meaningful JSON strings stay exact.
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    kb = {k: v for k, v in metadata["kb"].items() if k not in ("built_at", "cache_hit")}
    return cache_key(
        kind,
        digest,
        profile,
        engine=json.dumps(metadata["policy"], sort_keys=True),
        rubrics=metadata["scores"]["scorer"]["rubrics_digest"],
        model=metadata["scores"]["scorer"]["model_digest"],
        kb_snapshot=metadata["kb"]["snapshot"],
        extra={"kb": kb, "scores": metadata["scores"], "format": "run-cache@v1"},
    )


def without_fetch_time(value: dict[str, Any]) -> dict[str, Any]:
    return {
        **value,
        "evidence": [{k: v for k, v in e.items() if k != "retrieved_at"} for e in value.get("evidence", [])],
    }
