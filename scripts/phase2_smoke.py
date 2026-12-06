"""Run inside the authorized orchestrator pod; never print its internal credential."""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx

from services.tools.policy import sanitize
from shared.contracts import Evidence


def main() -> None:
    started = time.perf_counter()
    with httpx.Client(
        timeout=60, trust_env=False, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}
    ) as client:

        def call(method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
            response = client.request(method, url, json=body)
            response.raise_for_status()
            return cast(dict[str, Any], response.json())

        snapshot = call("GET", "http://kb:8000/snapshot")
        assert snapshot["ready"] and snapshot["cards"] >= 1500 and len(snapshot["sources"]) >= 3
        assert not snapshot["synthetic"] and snapshot["dimensions"] == 384
        source = call("GET", "http://scouts:8000/snapshot")
        catalog = {card["id"]: card for card in source["cards"]}
        assert all(sanitize(card["text"])[0] == card["text"] for card in catalog.values())
        travel = call(
            "POST",
            "http://kb:8000/search",
            {"question": "Book accommodation for travel", "source": "ycombinator"},
        )
        evidence = [Evidence.model_validate(row) for row in travel["evidence"]]
        assert evidence and all(row.source == "ycombinator" for row in evidence)
        assert any(row.card_id == "ycombinator:airbnb" for row in evidence)
        before = datetime.now(UTC).date()
        after = before - timedelta(days=30)
        dates = call(
            "POST",
            "http://kb:8000/search",
            {
                "question": "new software project",
                "published_after": after.isoformat(),
                "published_before": before.isoformat(),
            },
        )
        assert dates["evidence"]
        for row in dates["evidence"]:
            published = catalog[row["card_id"]]["published_at"]
            assert published and after <= datetime.fromisoformat(published).date() <= before
        analysis = call("GET", "http://analyst:8000/niches")
        assert analysis["cards"] == snapshot["cards"]
        assert sum(n["card_count"] for n in analysis["niches"]) == snapshot["cards"]
        niche = analysis["niches"][0]
        filtered = call(
            "POST", "http://kb:8000/search", {"question": "software project", "niche": niche["id"]}
        )
        assert filtered["evidence"] and all(
            row["card_id"] in niche["card_ids"] for row in filtered["evidence"]
        )
        repeated = call("POST", "http://kb:8000/ingest", {"cards": source["cards"]})
        assert repeated["snapshot"] == snapshot["snapshot"] and repeated["chunks_embedded"] == 0
        cached = call("GET", "http://analyst:8000/niches")
        assert cached["cache_hit"]
        restored = call(
            "POST", "http://kb:8000/search", {"question": "software project", "niche": niche["id"]}
        )
        assert restored["evidence"]
    print(
        json.dumps(
            {
                "scope": "Real deployed pipeline; AI-generated smoke queries, not the human benchmark",
                "cards": snapshot["cards"],
                "chunks": snapshot["chunks"],
                "sources": snapshot["sources"],
                "snapshot": snapshot["snapshot"],
                "embedding": snapshot["embedding"],
                "niches": len(analysis["niches"]),
                "source_filter": "passed",
                "publication_dates": "passed",
                "named_niche_filter": "passed",
                "reingestion": "idempotent; zero repeated embeddings",
                "analyst_cache_and_map_republication": "passed",
                "source_command_audit": "passed",
                "sample_citations": [{"id": e.evidence_id, "url": str(e.url)} for e in evidence],
                "human_benchmark": "FILL",
                "elapsed_seconds": round(time.perf_counter() - started, 3),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
