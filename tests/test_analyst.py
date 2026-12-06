from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from services.analyst.analysis import analyze
from services.analyst.api import create_app
from shared.runtime import Settings


def payload():
    rows = []
    for i in range(120):
        billing = i < 60
        rows.append(
            {
                "card": {
                    "id": f"fixture:{i:03d}",
                    "name": "Billing invoices" if billing else "Calendar scheduling",
                    "summary": "Invoice payments for billing"
                    if billing
                    else "Calendar booking and scheduling",
                    "source": "github" if i % 2 else "hackernews",
                    "published_at": "2026-10-01T00:00:00Z",
                    "customer": "Not explicitly labelled by source",
                    "problem": "Unit fixture problem",
                },
                "vector": [1.0, 0.0] if billing else [0.0, 1.0],
            }
        )
    return {"snapshot": {"ready": True, "snapshot": "fixture-snapshot"}, "cards": rows}


def test_clusters_are_named_reproducible_and_account_for_every_card():
    data, now = payload(), datetime(2026, 11, 30, tzinfo=UTC)
    first = analyze(data, now)
    data["cards"].reverse()
    second = analyze(data, now)
    assert first == second
    assert len(first["niches"]) == 2
    assert sum(niche["card_count"] for niche in first["niches"]) == 120
    assert len({card for niche in first["niches"] for card in niche["card_ids"]}) == 120
    assert all(niche["name"] and niche["evidence_card_ids"] for niche in first["niches"])


def test_monthly_counts_and_gaps_are_evidence_statistics_not_market_claims():
    result = analyze(payload())
    assert sum(sum(n["monthly_source_records"].values()) for n in result["niches"]) == 120
    for niche in result["niches"]:
        assert niche["features"]["customer_label_coverage"] == 0
        assert niche["features"]["problem_label_coverage"] == 1
        assert any(gap["kind"] == "customer_evidence" for gap in niche["gaps"])
    assert "not revenue" in result["limitations"][0]


def test_invalid_or_empty_embeddings_are_rejected():
    data = payload()
    data["cards"][0]["vector"] = [float("nan"), 0]
    with pytest.raises(ValueError, match="Malformed"):
        analyze(data)
    with pytest.raises(ValueError, match="populated"):
        analyze({"cards": [], "snapshot": {"ready": False}})


def test_api_caches_by_snapshot_and_requires_internal_auth(tmp_path, monkeypatch):
    class KB:
        calls = 0

        def call(self, method, path, body=None, params=None):
            if path == "/niches":
                return {"assigned_cards": 120}
            if path == "/snapshot":
                return payload()["snapshot"]
            self.calls += 1
            return payload()

    monkeypatch.setenv("ANALYST_CACHE_PATH", str(tmp_path / "analysis.json"))
    kb = KB()
    settings = Settings(service_token="unit-test-analyst-token-123456789")
    client = TestClient(create_app(settings, kb))
    assert client.get("/niches").status_code == 401
    client.headers["X-Service-Token"] = settings.service_token
    assert not client.get("/niches").json()["cache_hit"]
    assert client.get("/niches").json()["cache_hit"] and kb.calls == 1


def test_source_activity_classifications_use_observed_cohorts():
    from services.analyst.analysis import classify_activity

    now = datetime(2026, 11, 30, tzinfo=UTC)
    assert classify_activity({"2026-07": 10, "2026-11": 20}, 0.05, now)["classification"] == "rising"
    assert classify_activity({"2026-07": 10, "2026-11": 10}, 0.05, now)["classification"] == "flat"
    assert classify_activity({"2026-07": 10, "2026-11": 8}, 0.3, now)["classification"] == "saturated"
    assert classify_activity({}, 0.3, now)["classification"] == "insufficient_evidence"
