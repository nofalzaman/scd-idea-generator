import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.tools.api import create_app
from services.tools.budget import BudgetDenied, BudgetUnavailable, HostedPolicy, load_policy, reserve
from services.tools.fetch import Fetcher
from services.tools.gemini import GeminiTransport
from shared.runtime import Settings
from shared.scoring import ScoreReply, abstain
from tests.test_application import TOKEN
from tests.test_real_validation import request

NOW = datetime.now(UTC)


def policy(**changes):
    return HostedPolicy.model_validate(
        {
            "enabled": True,
            "version": "fixture@v1",
            "model": "gemini-fixture",
            "tier": "paid",
            "pricing_reference": "https://ai.google.dev/gemini-api/docs/pricing",
            "verified_by": "Transport fixture, not deployed pricing",
            "verified_at": NOW - timedelta(minutes=1),
            "expires_at": NOW + timedelta(days=1),
            "model_max_input_tokens": 1000,
            "model_max_thinking_tokens": 0,
            "max_output_tokens": 700,
            "provider_attempts": 2,
            "input_usd_per_million": "1",
            "output_usd_per_million": "2",
            "daily_usd_limit": "0.0192",
            "idea_usd_limit": "0.0192",
            "daily_request_limit": 100,
            "idea_request_limit": 4,
            **changes,
        }
    )


@pytest.mark.parametrize(
    "change",
    [
        {"tier": "free"},
        {"input_usd_per_million": "NaN"},
        {"daily_usd_limit": -1},
        {"provider_attempts": 3},
        {"max_output_tokens": 701},
        {"pricing_reference": "https://unrelated.example/pricing"},
        {"expires_at": NOW + timedelta(days=31)},
        {"daily_request_limit": True},
    ],
)
def test_invalid_or_unbounded_policy_is_rejected(change):
    with pytest.raises(ValueError):
        policy(**change)


def test_missing_disabled_expired_or_changed_model_fails_closed(tmp_path):
    path = tmp_path / "policy.json"
    with pytest.raises(BudgetUnavailable):
        load_policy(path, "gemini-fixture", NOW)
    path.write_text('{"enabled":false}')
    with pytest.raises(BudgetUnavailable):
        load_policy(path, "gemini-fixture", NOW)
    path.write_text(policy().model_dump_json())
    for model, at in [("gemini-other", NOW), ("gemini-fixture", NOW + timedelta(days=2))]:
        with pytest.raises(BudgetUnavailable):
            load_policy(path, model, at)


def test_exact_integer_reservation_and_cross_role_scope_persist(tmp_path):
    p = policy()
    assert p.reservation_micro() == 4800  # 2 * (1000*$1 + 700*$2) / million.
    value = request()
    ledger = tmp_path / "ledger.sqlite"
    for role in ["demand", "competition", "feasibility", "risk"]:
        receipt = reserve(ledger, p, value.model_copy(update={"role": role}), TOKEN, NOW)
        assert receipt["reserved_usd"] == "0.0048"
        assert receipt["kind"] == "conservative_reservation_not_billing"
    with pytest.raises(BudgetDenied):
        reserve(ledger, p.model_copy(update={"version": "fixture@v2"}), value, TOKEN, NOW)
    with sqlite3.connect(ledger) as db:
        rows = db.execute("SELECT reserved_micro,requests FROM hosted_budget_v1").fetchall()
        assert rows == [(19200, 4), (19200, 4)]
    assert value.idea.text.encode() not in ledger.read_bytes()


def test_concurrent_instances_cannot_overspend_daily_allowance(tmp_path):
    ledger = tmp_path / "shared.sqlite"
    p = policy(daily_usd_limit="0.0096", idea_usd_limit="1")
    value = request()

    def attempt(index):
        changed = value.model_copy(update={"idea": value.idea.model_copy(update={"title": f"Idea {index}"})})
        try:
            reserve(ledger, p, changed, TOKEN, NOW)
            return True
        except BudgetDenied:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(16))) == 2


def test_request_cap_still_bounds_explicit_free_tier_and_failed_attempts(tmp_path):
    p = policy(
        tier="free",
        input_usd_per_million="0",
        output_usd_per_million="0",
        daily_usd_limit="0",
        idea_usd_limit="0",
        daily_request_limit=1,
    )
    ledger = tmp_path / "ledger.sqlite"
    assert reserve(ledger, p, request(), TOKEN, NOW)["reserved_usd"] == "0"
    with pytest.raises(BudgetDenied):
        reserve(ledger, p, request(), TOKEN, NOW)
    with pytest.raises(BudgetUnavailable):
        reserve(tmp_path / "missing" / "ledger.sqlite", p, request(), TOKEN, NOW)


def test_route_reserves_before_provider_and_never_refunds_failure(tmp_path, monkeypatch):
    path = tmp_path / "policy.json"
    path.write_text(policy(idea_request_limit=1).model_dump_json())
    monkeypatch.setenv("HOSTED_BUDGET_POLICY", str(path))
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-fixture")
    ledger = tmp_path / "tools.sqlite"
    calls = []

    def provider(value, key, model, **kwargs):
        with sqlite3.connect(ledger) as db:
            assert db.execute("SELECT SUM(requests) FROM hosted_budget_v1").fetchone()[0] == 2
        calls.append(model)
        raise HTTPException(503, "Fixture provider failure")

    monkeypatch.setattr("services.tools.api.gemini_score", provider)
    client = TestClient(create_app(Settings(service_token=TOKEN), Fetcher(ledger)))
    payload = request().model_dump(mode="json")
    headers = {"X-Service-Token": TOKEN}
    assert client.post("/score-hosted", json=payload, headers=headers).status_code == 503
    assert client.post("/score-hosted", json=payload, headers=headers).status_code == 429
    assert len(calls) == 1


def test_unconfigured_route_makes_no_provider_call_and_receipt_is_not_billing(tmp_path, monkeypatch):
    path = tmp_path / "policy.json"
    monkeypatch.setenv("HOSTED_BUDGET_POLICY", str(path))
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-fixture")
    calls = []

    def provider(value, *args, **kwargs):
        calls.append(True)
        return ScoreReply(scores=abstain(value, "Fixture transport output"), attempts=1)

    monkeypatch.setattr("services.tools.api.gemini_score", provider)
    client = TestClient(create_app(Settings(service_token=TOKEN), Fetcher(tmp_path / "tools.sqlite")))
    headers = {"X-Service-Token": TOKEN}
    payload = request().model_dump(mode="json")
    assert client.post("/score-hosted", json=payload, headers=headers).status_code == 503
    assert not calls
    path.write_text(policy().model_dump_json())
    response = client.post("/score-hosted", json=payload, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["cost_measured"] is False
    assert body["scores"][0]["features"]["hosted_budget"]["reserved_usd"] == "0.0048"


def test_transport_enforces_reserved_attempt_and_input_output_envelopes(monkeypatch):
    original = httpx.Client
    calls = []

    def handler(req):
        body = json.loads(req.content)
        assert body["generationConfig"]["candidateCount"] == 1
        assert body["generationConfig"]["maxOutputTokens"] == 700
        calls.append(True)
        return httpx.Response(200, json={"candidates": []})

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler))
    )
    body = {
        "messages": [{"role": "system", "content": "Rules"}, {"role": "user", "content": "Text"}],
        "format": {"type": "object"},
    }

    def incoming():
        return httpx.Request("POST", "http://fixture", json=body)

    small = GeminiTransport("fixture-key", "gemini-fixture", max_input_tokens=1)
    assert small.handle_request(incoming()).status_code == 413 and not calls
    transport = GeminiTransport("fixture-key", "gemini-fixture", max_input_tokens=5000)
    assert [transport.handle_request(incoming()).status_code for _ in range(3)] == [200, 200, 429]
    assert len(calls) == 2


def test_ambiguous_policy_and_corrupt_ledger_fail_closed(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text('{"enabled":false,"enabled":true}')
    with pytest.raises(BudgetUnavailable):
        load_policy(path, "gemini-fixture", NOW)
    ledger = tmp_path / "ledger.sqlite"
    reserve(ledger, policy(), request(), TOKEN, NOW)
    with sqlite3.connect(ledger) as db:
        db.execute("UPDATE hosted_budget_v1 SET reserved_micro=-1")
    with pytest.raises(BudgetUnavailable):
        reserve(ledger, policy(), request(), TOKEN, NOW)


def test_declared_thinking_envelope_is_reserved_even_when_visible_output_is_capped():
    assert policy(model_max_thinking_tokens=1000).reservation_micro() == 8800
