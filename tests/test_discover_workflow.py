"""Native persisted parent/child workflow using explicitly labelled transport fixtures."""

from pathlib import Path
from typing import Any

from services.ideation.api import DebateReply
from services.orchestrator.discover import DiscoverWorkflow
from shared.agents import Hypothesis
from tests.test_real_validation import state, system


class Ideas:
    def __init__(self, empty: bool = False):
        self.calls = 0
        self.empty = empty

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        self.calls += 1
        assert body is not None
        evidence = body["evidence"][0]
        return DebateReply(
            hypotheses=[]
            if self.empty
            else [
                Hypothesis(
                    idea={"title": "Persisted discover child", "text": "A scoped workflow transport project"},
                    rationale="A source premise used only in this transport fixture",
                    evidence_ids=[evidence["evidence_id"]],
                    support=[{"evidence_id": evidence["evidence_id"], "quote": evidence["quote"][:60]}],
                )
            ],
            missing=["Critic could not establish a premise"] if self.empty else [],
            debate_rounds=1,
        ).model_dump(mode="json")


def setup(tmp_path: Path, budget: int = 80000, empty: bool = False) -> Any:
    validate, original, store, kb, agents = system(tmp_path, budget=budget)
    parent = store.call(
        "POST", "/runs", {**original["input"], "kind": "discover", "request_id": "parent-discover"}
    )
    ideas = Ideas(empty)
    return DiscoverWorkflow(validate, ideas), parent, store, ideas, agents


def test_discover_resumes_child_and_links_only_completed_validation(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path)
    flow.execute(parent)
    paused = state(store, parent)
    assert paused["status"] == "WAITING_CLARIFICATION" and paused["discovery"] is None
    assert paused["pending"]["context"]["child_run_id"] != parent["run_id"]
    flow.execute(paused, {"target_customer": "Student maintainers", "estimated_hours": 20})
    finished = state(store, parent)
    if finished["status"] == "WAITING_APPROVAL":
        flow.execute(finished, {"approved": True})
        finished = state(store, parent)
    assert finished["status"] == "SUCCEEDED" and finished["result"] is None
    child_id = finished["discovery"]["candidates"][0]["validation_run_id"]
    child = store.call("GET", f"/runs/{child_id}", params={"user_id": parent["user_id"]})
    assert child["status"] == "SUCCEEDED" and child["result"]["verdict"] == "GO"
    assert agents.calls == 1 and ideas.calls == 1
    flow.execute(paused, {"target_customer": "Stale replacement", "estimated_hours": 1})
    assert agents.calls == 1 and ideas.calls == 1


def test_discover_decline_before_ideation_makes_no_provider_call(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path, budget=1)
    flow.execute(parent)
    paused = state(store, parent)
    assert paused["status"] == "WAITING_APPROVAL" and ideas.calls == 0
    flow.execute(paused, {"approved": False})
    assert state(store, parent)["status"] == "DECLINED"
    assert ideas.calls == 0 and agents.calls == 0


def test_unverified_debate_completes_empty_with_missing_evidence(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path, empty=True)
    flow.execute(parent)
    result = state(store, parent)
    assert result["status"] == "SUCCEEDED" and result["result"] is None
    assert result["discovery"]["candidates"] == []
    assert result["discovery"]["missing"] == ["Critic could not establish a premise"]
    assert agents.calls == 0


def test_declined_child_is_terminal_and_never_mislabeled_as_a_verdict(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path, budget=1)
    flow.execute(parent)
    flow.execute(state(store, parent), {"approved": True})
    flow.execute(state(store, parent), {"target_customer": "Developers", "estimated_hours": 20})
    paused = state(store, parent)
    assert paused["status"] == "WAITING_APPROVAL"
    flow.execute(paused, {"approved": False})
    finished = state(store, parent)
    assert finished["status"] == "SUCCEEDED" and finished["discovery"]["missing"]
    child_id = finished["discovery"]["candidates"][0]["validation_run_id"]
    child = store.call("GET", f"/runs/{child_id}", params={"user_id": parent["user_id"]})
    assert child["status"] == "DECLINED" and child["result"] is None and agents.calls == 0


def test_forged_hypothesis_reference_fails_before_child_model_use(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path)
    original_call = ideas.call

    def forged(*args: Any, **kwargs: Any) -> Any:
        result = original_call(*args, **kwargs)
        result["hypotheses"][0]["evidence_ids"] = ["invented"]
        return result

    ideas.call = forged
    flow.execute(parent)
    assert state(store, parent)["status"] == "FAILED" and agents.calls == 0


def test_aggregate_child_reservations_cannot_exceed_parent_hard_limit(tmp_path: Path) -> None:
    flow, parent, store, ideas, agents = setup(tmp_path)
    original_call = ideas.call

    def several(*args: Any, **kwargs: Any) -> Any:
        result = original_call(*args, **kwargs)
        first = result["hypotheses"][0]
        result["hypotheses"] = [
            {**first, "idea": {**first["idea"], "title": f"Candidate {i}"}} for i in range(3)
        ]
        return result

    ideas.call = several
    flow.execute(parent)
    for _ in range(10):
        current = state(store, parent)
        if current["status"] == "SUCCEEDED":
            break
        assert current["status"] in ("WAITING_APPROVAL", "WAITING_CLARIFICATION")
        flow.execute(
            current,
            {"approved": True}
            if current["status"] == "WAITING_APPROVAL"
            else {"target_customer": "Developers", "estimated_hours": 20},
        )
    result = state(store, parent)
    assert result["status"] == "SUCCEEDED" and len(result["discovery"]["candidates"]) == 3
    events = store.call("GET", f"/runs/{parent['run_id']}/events", params={"user_id": parent["user_id"]})
    reserved = 49152 + sum(
        e["data"].get("reserved_tokens_upper_bound", 0)
        for e in events
        if e["kind"] == "agent" and e["agent"] == "validators"
    )
    assert reserved <= flow.validate.hard_token_limit
    assert ideas.calls == 1
