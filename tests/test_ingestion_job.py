import hashlib
from datetime import UTC, datetime

import pytest
from pydantic import HttpUrl

from jobs.ingestion.run import validate_snapshot
from shared.contracts import IdeaCard


def fixture():
    cards = [
        IdeaCard(
            id=f"unit-fixture:{source}",
            name="Unit fixture",
            summary="Unit fixture source record",
            problem="unit",
            customer="unit",
            niche_tags=[],
            source=source,
            url=HttpUrl(f"https://example.invalid/{source}"),
            text="Unit fixture source record",
            fetched_at=datetime(2026, 11, 30, tzinfo=UTC),
            independent_source=source,
        )
        for source in ["github", "hackernews", "ycombinator"]
    ]
    manifest = {
        "sha256": hashlib.sha256("".join(c.model_dump_json() + "\n" for c in cards).encode()).hexdigest(),
        "cards": 3,
        "sources": {"github": 1, "hackernews": 1, "ycombinator": 1},
    }
    return [card.model_dump(mode="json") for card in cards], manifest


def test_job_verifies_digest_schema_and_platform_counts():
    rows, manifest = fixture()
    assert len(validate_snapshot(rows, manifest, minimum=3)) == 3
    with pytest.raises(ValueError, match="too small"):
        validate_snapshot(rows, manifest)
    manifest["sha256"] = "corrupt"
    with pytest.raises(ValueError, match="digest"):
        validate_snapshot(rows, manifest, minimum=3)


def test_job_rejects_disagreeing_manifest_counts():
    rows, manifest = fixture()
    manifest["sources"]["github"] = 2
    with pytest.raises(ValueError, match="counts"):
        validate_snapshot(rows, manifest, minimum=3)
