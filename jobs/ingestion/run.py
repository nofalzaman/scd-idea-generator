import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

from shared.contracts import IdeaCard


def validate_snapshot(
    rows: list[dict[str, Any]], manifest: dict[str, Any], minimum: int = 1500
) -> list[IdeaCard]:
    cards = [IdeaCard.model_validate(row) for row in rows]
    raw = "".join(card.model_dump_json() + "\n" for card in cards).encode()
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Source snapshot digest mismatch")
    if len(cards) < minimum or len({card.id for card in cards}) != len(cards):
        raise ValueError("Snapshot is too small or contains repeated record IDs")
    if any(card.synthetic for card in cards) or len({card.source for card in cards}) < 3:
        raise ValueError("A real three-platform snapshot is required")
    if dict(Counter(card.source for card in cards)) != manifest["sources"] or len(cards) != manifest["cards"]:
        raise ValueError("Source snapshot counts disagree")
    return cards


def main() -> None:
    token = os.environ["SERVICE_TOKEN"]
    with httpx.Client(timeout=900, trust_env=False, headers={"X-Service-Token": token}) as client:
        scouts = os.environ.get("SCOUTS_URL")
        if scouts:
            response = client.get(scouts + "/snapshot", timeout=30)
            response.raise_for_status()
            source = response.json()
            rows, manifest = source["cards"], source["manifest"]
        else:
            path = Path(os.environ.get("SOURCE_SNAPSHOT", "data/snapshots/public-cards.jsonl"))
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        cards = validate_snapshot(rows, manifest)
        response = client.post(
            os.environ.get("KB_INGEST_URL", "http://kb-ingest:8000") + "/ingest",
            json={"cards": [card.model_dump(mode="json") for card in cards]},
        )
        response.raise_for_status()
        result = response.json()
        if result["cards"] < 1500 or len(result["sources"]) < 3:
            raise RuntimeError("Post-ingestion count/platform requirement failed")
        print(json.dumps({"source_sha256": manifest["sha256"], "snapshot": result}), flush=True)


if __name__ == "__main__":
    main()
