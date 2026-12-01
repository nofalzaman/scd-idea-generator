"""Critic transport fixtures verify code decisions, not semantic model accuracy."""

from pathlib import Path
from typing import Any

import pytest

from services.orchestrator.challenge import ChallengeWorkflow
from shared.agents import AgentReply, AgentRequest, Judgement
from tests.test_real_validation import state, system


class Critic:
    def __init__(self, status: str = "supported", broken: bool = False):
        self.status, self.broken, self.calls = status, broken, 0

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        self.calls += 1
        value = AgentRequest.model_validate(body)
        assert value.purpose == "objection" and value.claims[0].original_claim
        claim = value.claims[0]
        return AgentReply(
            model="fixture-judge",
            attempts=1,
            tokens_in=20,
            error="Invalid local output" if self.broken else None,
            judgements=[]
            if self.broken
            else [
                Judgement(
                    claim_id=claim.claim_id,
                    status=self.status,
                    confidence=0 if self.status == "insufficient" else 0.9,
                    reason="Labelled transport judgement only",
                    evidence_ids=[] if self.status == "insufficient" else claim.evidence_ids,
                    support=[]
                    if self.status == "insufficient"
                    else [{"evidence_id": claim.evidence_ids[0], "quote": value.evidence[0].quote[:60]}],
                )
            ],
        ).model_dump(mode="json")


def revision(
    store, base, text="The source does not establish repeated user pain.", key="challenge-retry-key"
):
    snapshot = store.call("GET", f"/runs/{base['run_id']}/evaluation", params={"user_id": base["user_id"]})
    return store.call(
        "POST",
        "/runs",
        {
            **base["input"],
            "idea": snapshot["idea"],
            "idea_id": base["idea_id"],
            "request_id": key,
            "origin": {
                "action": "challenge",
                "base_run_id": base["run_id"],
                "challenge": {
                    "dimension": "demand_pain",
                    "objection": text,
                    "evidence_ids": [snapshot["input"]["evidence"][0]["evidence_id"]],
                },
            },
        },
    )


def score(run):
    return next(s for s in run["result"]["scores"] if s["dimension"] == "demand_pain")["score"]


@pytest.mark.parametrize(
    "judgement,broken,expected",
    [
        ("supported", False, 3.5),
        ("contradicted", False, 4),
        ("insufficient", False, 4),
        ("supported", True, 4),
    ],
)
def test_only_accepted_attributed_objections_lower_a_score(
    tmp_path: Path, judgement: str, broken: bool, expected: float
) -> None:
    flow, base, store, kb, agents = system(tmp_path)
    flow.execute(base)
    base = state(store, base)
    child = revision(store, base)
    critic = Critic(judgement, broken)
    ChallengeWorkflow(flow, critic).execute(child)
    result = state(store, child)
    assert result["status"] == "SUCCEEDED" and result["version"] == 2 and score(result) == expected
    assert score(state(store, base)) == 4 and agents.calls == 1
    assert critic.calls == 1


def test_same_objection_is_not_penalized_twice_and_two_accepted_ones_cap_at_one_point(tmp_path: Path) -> None:
    flow, base, store, kb, agents = system(tmp_path)
    flow.execute(base)
    base = state(store, base)
    critic = Critic()
    worker = ChallengeWorkflow(flow, critic)
    first = revision(store, base)
    worker.execute(first)
    first = state(store, first)
    repeated = revision(store, first, key="repeated-objection-key")
    worker.execute(repeated)
    repeated = state(store, repeated)
    assert score(repeated) == 3.5 and critic.calls == 1
    for i in range(2):
        next_run = revision(
            store,
            repeated,
            text=f"Different supported objection number {i} to the same premise.",
            key=f"new-objection-{i}",
        )
        worker.execute(next_run)
        repeated = state(store, next_run)
    assert score(repeated) == 3 and score(state(store, base)) == 4


def test_challenge_approval_decline_skips_critic_and_preserves_original(tmp_path: Path) -> None:
    flow, base, store, kb, agents = system(tmp_path)
    flow.execute(base)
    base = state(store, base)
    flow.token_budget = 1
    critic = Critic()
    worker = ChallengeWorkflow(flow, critic)
    child = revision(store, base)
    worker.execute(child)
    paused = state(store, child)
    assert paused["status"] == "WAITING_APPROVAL" and critic.calls == 0
    worker.execute(paused, {"approved": False})
    assert (
        state(store, child)["status"] == "DECLINED" and score(state(store, base)) == 4 and critic.calls == 0
    )
