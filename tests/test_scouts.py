import argparse
import hashlib
import json
import threading
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from services.scouts.api import create_app
from services.scouts.collect import github_cards, hn_card, yc_card
from shared.runtime import Settings

FETCHED = "2026-11-30T00:00:00+00:00"


def test_github_converter_keeps_only_public_original_projects():
    item = {
        "id": 1,
        "full_name": "owner/billing",
        "description": "A public billing project that automates invoice processing for small companies.",
        "html_url": "https://github.com/owner/billing",
        "owner": {"login": "owner"},
        "topics": ["billing"],
    }
    result = github_cards(
        {
            "payload": {"items": [item, {**item, "id": 2, "private": True}, {**item, "id": 3, "fork": True}]},
            "fetched_at": FETCHED,
        }
    )
    assert len(result) == 1 and result[0].independent_source == "github-owner:owner"
    assert result[0].problem == "Not explicitly labelled by source"
    assert not result[0].synthetic


def test_deleted_or_empty_hn_items_are_not_cards():
    assert hn_card({"payload": None}) is None
    assert hn_card({"payload": {"deleted": True}}) is None


def test_hn_citation_points_to_story_without_following_product_url():
    value = hn_card(
        {
            "payload": {
                "id": 42,
                "time": 1700000000,
                "type": "story",
                "by": "builder",
                "title": "Show HN: Automating billing reconciliation for small businesses and startups",
                "url": "https://billing.example/",
            },
            "fetched_at": FETCHED,
        }
    )
    assert value and str(value.url) == "https://news.ycombinator.com/item?id=42"
    assert value.independent_source == "billing.example"


def test_yc_converter_excludes_founder_biographies():
    value = yc_card(
        {
            "text": (
                "Home\nCompanies\nDemo\nPublic billing automation serving small businesses and startups."
                "\nActive Founders\nUnnecessary biography and personal information"
            ),
            "url": "https://www.ycombinator.com/companies/demo",
            "fetched_at": FETCHED,
        },
        "demo",
    )
    assert value and value.name == "Demo" and "biography" not in value.text


def test_on_demand_collection_is_authenticated_and_serialized(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_DATA_PATH", str(tmp_path))
    started, release = threading.Event(), threading.Event()

    def collect(args):
        assert args.token == "unit-test-scout-service-token-123456"
        started.set()
        release.wait(timeout=5)
        args.output.with_suffix(".manifest.json").write_text(json.dumps({"cards": 0}), encoding="utf-8")

    monkeypatch.setattr("services.scouts.api.collect", collect)
    settings = Settings(
        service_token="unit-test-scout-service-token-123456", urls={"tools": "http://tools:8000"}
    )
    client = TestClient(create_app(settings))
    assert client.post("/collect", json={}).status_code == 401
    client.headers["X-Service-Token"] = settings.service_token
    first = client.post("/collect", json={})
    assert first.status_code == 202 and started.wait(timeout=2)
    assert client.post("/collect", json={}).status_code == 409
    assert client.get(f"/jobs/{first.json()['job_id']}").json()["status"] == "RUNNING"
    release.set()


def test_interrupted_jobs_are_marked_on_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_DATA_PATH", str(tmp_path))
    path = tmp_path / ("job-" + "a" * 32 + ".json")
    path.write_text(json.dumps({"job_id": "a" * 32, "status": "RUNNING"}), encoding="utf-8")
    create_app(
        Settings(service_token="unit-test-scout-service-token-123456", urls={"tools": "http://tools:8000"})
    )
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "INTERRUPTED"


def test_collection_refreshes_records_and_compacts_the_journal(tmp_path, monkeypatch):
    from services.scouts.collect import collect

    item = {
        "id": 1,
        "full_name": "owner/billing",
        "description": "Updated billing automation product description for small businesses and startups.",
        "html_url": "https://github.com/owner/billing",
        "owner": {"login": "owner"},
        "topics": [],
    }

    class Tools:
        def __init__(self, *args):
            pass

        def fetch(self, request):
            if request.source == "github":
                return {"payload": {"items": [item]}, "fetched_at": FETCHED}
            if request.source == "hackernews":
                return {"payload": []}
            return {"text": "No usable company description", "url": request.url(), "fetched_at": FETCHED}

    monkeypatch.setattr("services.scouts.collect.Tools", Tools)
    path = tmp_path / "cards.jsonl"
    old = github_cards(
        {
            "payload": {
                "items": [
                    {
                        **item,
                        "description": "Old billing automation for small businesses and startup companies.",
                    }
                ]
            },
            "fetched_at": FETCHED,
        }
    )[0]
    path.write_text(old.model_dump_json() + "\n", encoding="utf-8")
    collect(
        argparse.Namespace(
            tool_url="http://tools:8000", token="unit-fixture", output=path, github_pages=1, hn_items=0
        )
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and "Updated billing" in json.loads(lines[0])["summary"]
    assert not path.with_suffix(".journal.jsonl").exists()
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert manifest["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_committed_snapshot_has_verified_real_three_source_records():
    path = Path(__file__).resolve().parents[1] / "data/snapshots/public-cards.jsonl"
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) >= 1500 and len({row["id"] for row in rows}) == len(rows)
    assert set(Counter(row["source"] for row in rows)) == {"github", "hackernews", "ycombinator"}
    assert all(not row["synthetic"] for row in rows)
    assert manifest["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert manifest["cards"] == len(rows)
