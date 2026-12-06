from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from services.kb.api import create_app
from services.kb.index import Index, canonical_url, chunks
from shared.contracts import IdeaCard
from shared.runtime import Settings


class FixtureEmbedding:
    version = "synthetic-unit-test-v1"

    def embed(self, texts, query=False):
        return [
            [float(text.lower().count(word)) for word in ("billing", "calendar", "deploy")] + [1.0]
            for text in texts
        ]


def example(
    identifier="one", text="Billing invoices and payment reconciliation", source="github", days_old=0
):
    return IdeaCard(
        id=identifier,
        name=identifier,
        summary=text,
        text=text,
        problem="fixture",
        customer="fixture",
        niche_tags=["billing"],
        source=source,
        url=HttpUrl(f"https://example.invalid/{identifier}"),
        fetched_at=datetime.now(UTC) - timedelta(days=days_old),
        independent_source=identifier,
    )


def index(tmp_path):
    return Index(f"sqlite:///{tmp_path / 'kb.sqlite'}", FixtureEmbedding())


def test_duplicate_text_and_canonical_urls_are_not_counted_as_distinct(tmp_path):
    kb = index(tmp_path)
    first, duplicate = example(), example("two")
    report = kb.ingest([first, duplicate])
    assert report["cards"] == 1 and len(report["dropped"]) == 1
    assert (
        canonical_url("http://www.github.com/OWNER/PROJECT/?utm_source=demo#readme")
        == "https://github.com/owner/project"
    )


def test_stable_citations_and_snapshot_for_identical_input(tmp_path):
    kb, value = index(tmp_path), example()
    first = kb.ingest([value])
    result = kb.search("billing")
    second = kb.ingest([value])
    assert first["snapshot"] == second["snapshot"]
    assert result["evidence"][0]["evidence_id"] == kb.search("billing")["evidence"][0]["evidence_id"]
    assert result["evidence"][0]["quote"] == value.text
    assert result["ranks"][0]["bm25"] > 0


def test_unchanged_content_reuses_vectors(tmp_path):
    kb, value = index(tmp_path), example()
    kb.ingest([value])
    kb.embedder.embed = lambda *args, **kwargs: pytest.fail("Unchanged passages should not be re-embedded")
    assert kb.ingest([value])["chunks_embedded"] == 0


def test_human_query_evaluator_rejects_missing_or_generated_benchmark(tmp_path):
    from pydantic import ValidationError

    from services.kb.evaluate import Query, evaluate

    kb = index(tmp_path)
    kb.ingest([example()])
    query = Query(
        id="fixture-one",
        question="Find a billing project",
        expected_card_ids=["one"],
        rationale="Unit fixture source covers billing",
        author="unit fixture",
        authorship="human",
    )
    with pytest.raises(ValueError, match="twenty|20"):
        evaluate(kb, [query])
    with pytest.raises(ValidationError):
        Query.model_validate({**query.model_dump(), "authorship": "AI"})
    report = evaluate(kb, [query], minimum=1)
    assert report["metrics"]["recall_at_5"] == 1
    query.expected_card_ids = ["not-in-snapshot"]
    with pytest.raises(ValueError, match="outside"):
        evaluate(kb, [query], minimum=1)


def test_filters_and_distinct_card_results(tmp_path):
    kb = index(tmp_path)
    kb.ingest([example(), example("two", "Calendar scheduling and reminders", "hackernews", 10)])
    assert kb.search("calendar", source="hackernews")["evidence"][0]["card_id"] == "two"
    assert kb.search("calendar", source="github")["evidence"][0]["card_id"] == "one"
    assert len(kb.search("calendar", max_age_days=2)["evidence"]) == 1
    assert kb.search("calendar", tag="missing")["evidence"] == []


def test_failed_embedding_batch_preserves_previous_snapshot(tmp_path):
    kb = index(tmp_path)
    original = kb.ingest([example()])
    kb.embedder.embed = lambda *args, **kwargs: [[float("nan")]]
    with pytest.raises(ValueError, match="malformed"):
        kb.ingest([example("two", "New calendar scheduling project")])
    assert kb.snapshot()["snapshot"] == original["snapshot"]


def test_model_version_mismatch_and_synthetic_ingestion_are_rejected(tmp_path):
    kb = index(tmp_path)
    value = example()
    value.synthetic = True
    with pytest.raises(ValueError, match="non-synthetic"):
        kb.ingest([value])
    value.synthetic = False
    kb.ingest([value])
    kb.embedder.version = "different"
    with pytest.raises(ValueError, match="version mismatch"):
        kb.search("billing")


def test_repeated_and_long_passages_are_bounded_and_unique():
    assert len(chunks("billing " * 1000)) == len(set(chunks("billing " * 1000)))
    assert max(map(len, chunks("a" * 50000))) <= 10000
    with pytest.raises(ValueError):
        chunks("text", size=10, overlap=10)


def test_internal_api_auth_and_real_readiness(tmp_path):
    kb = index(tmp_path)
    token = "test-only-internal-kb-token-123456789"
    client = TestClient(create_app(Settings(service_token=token), kb))
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503
    assert client.get("/snapshot").status_code == 401
    client.headers["X-Service-Token"] = token
    assert client.post("/ingest", json={"cards": [example().model_dump(mode="json")]}).status_code == 200
    assert client.get("/ready").status_code == 200
    result = client.post("/search", json={"question": "billing"})
    assert result.status_code == 200 and result.json()["evidence"][0]["card_id"] == "one"


def test_wrong_model_is_unready_and_cannot_export_analysis(tmp_path):
    kb = index(tmp_path)
    kb.ingest([example()])
    kb.embedder.version = "different-model"
    settings = Settings(service_token="unit-model-mismatch-internal-token-123")
    client = TestClient(create_app(settings, kb))
    client.headers["X-Service-Token"] = settings.service_token
    assert client.get("/ready").status_code == 503
    assert client.get("/analysis-input").status_code == 503


def test_publication_dates_and_named_niche_filters(tmp_path):
    from datetime import date

    kb = index(tmp_path)
    old, new, unknown = (
        example("old"),
        example("new", "Calendar scheduling project"),
        example("unknown", "Deployment platform project"),
    )
    old.published_at = datetime(2026, 1, 1, tzinfo=UTC)
    new.published_at = datetime(2026, 11, 1, tzinfo=UTC)
    snapshot = kb.ingest([old, new, unknown])["snapshot"]
    assert [
        row["card_id"] for row in kb.search("project", published_after=date(2026, 11, 1))["evidence"]
    ] == ["new"]
    kb.assign_niches(
        {
            "snapshot": snapshot,
            "version": "unit-fixture",
            "niches": [
                {"id": "billing", "name": "Billing", "card_ids": ["old"]},
                {"id": "other", "name": "Other", "card_ids": ["new", "unknown"]},
            ],
        }
    )
    assert [row["card_id"] for row in kb.search("project", niche="billing")["evidence"]] == ["old"]
    with pytest.raises(ValueError, match="different snapshot"):
        kb.assign_niches({"snapshot": "stale", "niches": []})


def test_retrieval_gate_rejects_any_drop_below_baseline():
    from services.kb.evaluate import regression_pass

    baseline = {"query_hash": "unit-fixture", "metrics": {"recall_at_5": 0.8}}
    assert regression_pass(baseline, baseline)
    assert not regression_pass({"query_hash": "unit-fixture", "metrics": {"recall_at_5": 0.79}}, baseline)
    with pytest.raises(ValueError, match="same human"):
        regression_pass({"query_hash": "other"}, baseline)


def test_previous_index_serves_queries_while_new_embeddings_are_computed(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    kb = index(tmp_path)
    kb.ingest([example()])
    started, release = threading.Event(), threading.Event()
    embed = kb.embedder.embed

    def delayed(texts, query=False):
        if not query:
            started.set()
            release.wait(timeout=5)
        return embed(texts, query=query)

    kb.embedder.embed = delayed
    with ThreadPoolExecutor(max_workers=2) as pool:
        refresh = pool.submit(kb.ingest, [example("new", "Calendar scheduling project")])
        assert started.wait(timeout=2)
        try:
            response = pool.submit(kb.search, "billing").result(timeout=2)
            assert response["evidence"][0]["card_id"] == "one"
        finally:
            release.set()
        assert refresh.result(timeout=2)["cards"] == 1
