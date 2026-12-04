"""Cache state tests with explicit transport/scoring fixtures, not model evaluation."""

import copy
from pathlib import Path

import pytest

from tests.test_real_validation import KB, AgentService, request, state, system

IDENTITY = {
    "model_digest": "a" * 64,
    "rubrics_digest": "b" * 64,
    "prompt_digest": "c" * 64,
    "model": "fixture",
}


class Memory:
    def __init__(self):
        self.entries = {}
        self.ttls = []

    def get(self, key):
        return copy.deepcopy(self.entries.get(key))

    def put(self, key, value, ttl):
        self.entries[key] = copy.deepcopy(value)
        self.ttls.append(ttl)


class CachedKB(KB):
    def __init__(self, evidence):
        super().__init__(evidence)
        self.snapshot = "snapshot-a"

    def call(self, method, path, body=None, params=None):
        if path == "/snapshot":
            return {
                "ready": True,
                "snapshot": self.snapshot,
                "retrieval_digest": "retriever@v1",
                "embedding": "embedding-a",
            }
        result = super().call(method, path, body, params)
        result["snapshot"] = self.snapshot
        return result


class CachedAgents(AgentService):
    def __init__(self):
        super().__init__()
        self.metadata = {"scorer": dict(IDENTITY), "validators_digest": "validators-a"}

    def call(self, method, path, body=None, params=None):
        if path == "/metadata":
            return copy.deepcopy(self.metadata)
        result = super().call(method, path, body, params)
        for score in result["scores"]:
            score["features"]["scoring_identity"] = copy.deepcopy(self.metadata["scorer"])
        for agent in result["agents"].values():
            for score in agent["scores"]:
                score["features"]["scoring_identity"] = copy.deepcopy(self.metadata["scorer"])
        return result


class Policy:
    def __init__(self, real):
        self.real = real
        self.calls = 0

    def call(self, method, path, body=None, params=None):
        if path == "/verdict":
            self.calls += 1
        return self.real.call(method, path, body, params)


def setup(tmp_path):
    flow, base, store, kb, agents = system(tmp_path)
    flow.cache = Memory()
    flow.kb = CachedKB(request().evidence)
    flow.validators = CachedAgents()
    flow.verdict = Policy(flow.verdict)
    return flow, base, store


def another(store, base, number=1):
    return store.call("POST", "/runs", {**base["input"], "request_id": f"cache-new-run-{number}"})


def test_identical_inputs_reuse_retrieval_scores_and_verdict_with_new_run_identity(tmp_path: Path) -> None:
    flow, base, store = setup(tmp_path)
    flow.execute(base)
    assert state(store, base)["status"] == "SUCCEEDED"
    flow.token_budget = 1  # A cache hit must not ask for a model allowance or claim new spend.
    second = another(store, base)
    flow.execute(second)
    result = state(store, second)
    assert result["status"] == "SUCCEEDED" and result["result"]["run_id"] == second["run_id"]
    assert flow.kb.calls == 1 and flow.validators.calls == 1 and flow.verdict.calls == 1
    events = store.call("GET", f"/runs/{second['run_id']}/events", params={"user_id": base["user_id"]})
    assert {e["data"]["stage"] for e in events if e["kind"] == "cache" and e["data"].get("hit")} == {
        "retrieval",
        "scores",
        "verdict",
    }
    spend = next(e for e in events if e["kind"] == "spend")
    assert spend["data"]["tokens_in"] == 0 and spend["data"]["tokens_out"] == 0
    assert spend["data"]["cost_usd"] == 0 and spend["data"]["cost_measured"]
    assert set(flow.cache.ttls) == {300, 600}


@pytest.mark.parametrize(
    "changed", ["model_digest", "rubrics_digest", "prompt_digest", "snapshot", "profile"]
)
def test_changed_provenance_or_profile_misses_cache(tmp_path: Path, changed: str) -> None:
    flow, base, store = setup(tmp_path)
    flow.execute(base)
    if changed == "snapshot":
        flow.kb.snapshot = "snapshot-b"
    elif changed == "profile":
        base["input"]["profile"] = {**base["input"]["profile"], "version": 2}
    else:
        flow.validators.metadata["scorer"][changed] = "d" * 64
    second = another(store, base)
    flow.execute(second)
    assert state(store, second)["status"] == "SUCCEEDED" and flow.validators.calls == 2


def test_whatif_always_recomputes_engine_even_with_identical_scorer_inputs(tmp_path: Path) -> None:
    flow, base, store = setup(tmp_path)
    flow.execute(base)
    payload = {
        **base["input"],
        "idea_id": base["idea_id"],
        "request_id": "whatif-cached-input",
        "origin": {"action": "whatif", "base_run_id": base["run_id"]},
    }
    second = store.call("POST", "/runs", payload)
    flow.execute(second)
    assert state(store, second)["version"] == 2 and flow.validators.calls == 1 and flow.verdict.calls == 2


def test_unavailable_cache_falls_back_to_normal_evaluation(tmp_path: Path) -> None:
    flow, base, store = setup(tmp_path)

    class Broken:
        def get(self, *args):
            raise RuntimeError("fixture unavailable")

        def put(self, *args):
            raise RuntimeError("fixture unavailable")

    flow.cache = Broken()
    flow.execute(base)
    assert state(store, base)["status"] == "SUCCEEDED" and flow.validators.calls == 1


def test_invalid_score_cache_is_discarded_and_recomputed(tmp_path: Path) -> None:
    flow, base, store = setup(tmp_path)
    flow.execute(base)
    for key in list(flow.cache.entries):
        if ":scores:" in key:
            flow.cache.entries[key] = {"agents": {}}
    second = another(store, base)
    flow.execute(second)
    assert state(store, second)["status"] == "SUCCEEDED" and flow.validators.calls == 2


def test_transient_scorer_failures_are_not_remembered_as_verdicts(tmp_path: Path) -> None:
    flow, base, store = setup(tmp_path)
    original = flow.validators.call

    def unavailable(method, path, body=None, params=None):
        result = original(method, path, body, params)
        if path == "/validate":
            for score in result["scores"]:
                score.update(score=None, confidence=0, evidence_ids=[])
            for reply in result["agents"].values():
                reply.update(error="Temporary fixture failure", fallback="unavailable")
                for score in reply["scores"]:
                    score.update(score=None, confidence=0, evidence_ids=[])
        return result

    flow.validators.call = unavailable
    flow.execute(base)
    second = another(store, base)
    flow.execute(second)
    assert state(store, second)["status"] == "SUCCEEDED" and flow.validators.calls == 2
    assert flow.verdict.calls == 2
    assert not any(":verdict:" in k or ":scores:" in k for k in flow.cache.entries)
