import hashlib
import json
import unicodedata
from typing import Any

from shared.contracts import Profile


def cache_key(
    kind: str,
    idea: str,
    profile: Profile,
    *,
    engine: str,
    rubrics: str,
    model: str,
    kb_snapshot: str,
    extra: dict[str, Any] | None = None,
) -> str:
    payload = {
        "kind": kind,
        "idea": " ".join(unicodedata.normalize("NFKC", idea).split()),
        "profile": profile.model_dump(mode="json"),
        "engine": engine,
        "rubrics": rubrics,
        "model": model,
        "kb_snapshot": kb_snapshot,
        "extra": extra or {},
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"idea-validator:{kind}:{digest}"
