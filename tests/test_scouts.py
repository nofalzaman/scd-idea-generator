import json
import threading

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
