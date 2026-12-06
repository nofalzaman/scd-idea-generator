"""Recorded cache protocol fixtures; no model acceptance or live Redis claims."""

import copy
from unittest.mock import patch

import pytest

from jobs.replay_validate import replay
from services.agentops.cache_replay import CacheOperation, CacheRecording
from services.orchestrator.cache import identity as actual_identity
from tests.test_real_validation import state
from tests.test_validate_replay import Sink
from tests.test_workflow_cache import another, setup


class Capture:
    def __init__(self, backend, run, broken=False):
        self.backend = backend
        self.user_id, self.run_id = run["user_id"], run["run_id"]
        self.identities, self.operations = [], []
        self.broken = broken

    def identity(self, *services):
        value = actual_identity(*services)
        self.identities.append(copy.deepcopy(value))
        return value

    def get(self, key):
        if self.broken:
            self.operations.append(CacheOperation(method="get", key=key, failed=True))
            raise RuntimeError("Explicit fixture cache outage")
        value = self.backend.get(key)
        self.operations.append(CacheOperation(method="get", key=key, value=copy.deepcopy(value)))
        return value

    def put(self, key, value, ttl):
        self.operations.append(
            CacheOperation(method="put", key=key, value=copy.deepcopy(value), ttl=ttl, failed=self.broken)
        )
        if self.broken:
            raise RuntimeError("Explicit fixture cache outage")
        self.backend.put(key, value, ttl)

    def recording(self):
        return CacheRecording(
            user_id=self.user_id,
            run_id=self.run_id,
            identities=self.identities,
            operations=self.operations,
        )


def captured(tmp_path, mode="warm"):
    flow, base, store = setup(tmp_path)
    if mode == "warm":
        flow.execute(base)
        run = another(store, base)
        flow.token_budget = 1
    else:
        run = base
    capture = Capture(flow.cache, run, broken=mode == "broken")
    flow.cache = capture
    backend = flow.validators
    originals = []

    class RecordReplies:
        def call(self, method, path, body=None, params=None):
            result = backend.call(method, path, body, params)
            if method == "POST":
                originals.append(copy.deepcopy(result))
            return result

    flow.validators = RecordReplies()
    sink = Sink()
    flow.trace_sink = sink
    initial = copy.deepcopy(run)
    with patch("services.orchestrator.real.identity", capture.identity):
        flow.execute(run)
    # Private capture keeps the full original dependency result. Ordinary M13 parent
    # summaries omit provider history and cannot prove a byte-exact cache write.
    for row in sink.rows:
        if row.tool == "validators" and row.kind == "tool_call":
            row.output = originals.pop(0)
    terminal = state(store, run)
    assert terminal["status"] == "SUCCEEDED"
    expected = {k: terminal.get(k) for k in ("status", "result", "error")}
    return initial, sink.rows, expected, capture.recording(), flow.token_budget


@pytest.mark.parametrize("mode", ["warm", "cold", "broken"])
def test_cache_replay_reexecutes_without_live_clients(tmp_path, monkeypatch, mode):
    initial, rows, expected, cache, budget = captured(tmp_path, mode)

    def forbidden(*args, **kwargs):
        raise AssertionError("Cache replay attempted a live client")

    monkeypatch.setattr("httpx.Client", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("redis.Redis.from_url", forbidden)
    result = replay(initial, rows, expected, token_budget=budget, cache_recording=cache)
    assert result["matches_expected"]
    assert result["cache_operations_replayed"] == len(cache.operations)
    assert result["cache_identities_replayed"] == 1
    if mode == "warm":
        assert result["dependency_calls"] == {"kb": 0, "validators": 0, "verdict": 0}
    else:
        assert result["dependency_calls"] == {"kb": 1, "validators": 1, "verdict": 1}


@pytest.mark.parametrize("change", ["key", "ttl", "value", "missing", "extra", "identity", "owner"])
def test_cache_mismatches_cannot_be_swallowed_by_supervisor(tmp_path, change):
    initial, rows, expected, cache, budget = captured(
        tmp_path, "cold" if change in ("ttl", "value") else "warm"
    )
    changed = cache.model_copy(deep=True)
    if change == "key":
        changed.operations[0].key = "idea-validator:retrieval:" + "0" * 64
    elif change in ("ttl", "value"):
        entry = next(op for op in changed.operations if op.method == "put")
        if change == "ttl":
            entry.ttl += 1
        else:
            entry.value["unexpected"] = "changed cache write"
    elif change == "missing":
        changed.operations.pop()
    elif change == "extra":
        changed.operations.append(changed.operations[-1].model_copy(deep=True))
    elif change == "identity":
        changed.identities[0]["scores"]["scorer"]["model_digest"] = "f" * 64
    else:
        changed.user_id = "another-student"
    with pytest.raises(ValueError, match="[Cc]ache"):
        replay(initial, rows, expected, token_budget=budget, cache_recording=changed)


def test_recorded_cache_preserves_text_and_rejects_credentials_or_nonfinite_values():
    key = "idea-validator:retrieval:" + "a" * 64
    value = {"nested": {"text": "  exact text\n "}}
    row = CacheOperation(method="get", key=key, value=value)
    assert CacheOperation.model_validate_json(row.model_dump_json()).value == value
    for bad in ({"api_key": "fixture"}, {"x": float("nan")}):
        with pytest.raises(ValueError):
            CacheOperation(method="get", key=key, value=bad)
    with pytest.raises(ValueError):
        CacheOperation(method="put", key=key, value={}, ttl=True)
    with pytest.raises(ValueError):
        CacheOperation(method="get", key=key, ttl=300)
    with pytest.raises(ValueError):
        CacheRecording(user_id="u", run_id="r", identities=[None] * 9, operations=[])


def test_summarized_provider_response_does_not_establish_exact_cache_write(tmp_path):
    initial, rows, expected, cache, budget = captured(tmp_path, "cold")
    for row in rows:
        if row.tool == "validators" and row.kind == "tool_call":
            for reply in row.output["agents"].values():
                reply.pop("call_history", None)
    with pytest.raises(ValueError, match="cache"):
        replay(initial, rows, expected, token_budget=budget, cache_recording=cache)
