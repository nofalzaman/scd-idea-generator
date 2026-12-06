"""State/transport fixtures; no market truth or judge-quality claim."""

from typing import Any

import pytest
from fastapi import HTTPException

from services.critic.api import Critic
from services.ideation.api import RESERVATION, DebateRequest, Ideation
from shared.agents import AgentReply, AgentRequest
from tests.test_agent_operations import value


class Models:
    def __init__(self, status: str = "supported", failure: bool = False):
        self.calls: list[str] = []
        self.status, self.failure = status, failure

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        assert body is not None
        v = AgentRequest.model_validate(body)
        self.calls.append(v.operation)
        if self.failure:
            raise HTTPException(502, "fixture dependency failure")
        evidence = v.evidence[0]
        if v.operation == "ideate":
            return AgentReply.model_validate(
                {
                    "model": "fixture",
                    "attempts": 1,
                    "tokens_in": 20,
                    "hypotheses": [
                        {
                            "idea": {"title": "Test workflow hypothesis", "text": "A scoped project"},
                            "rationale": "A factual source premise for transport testing.",
                            "evidence_ids": [evidence.evidence_id],
                            "support": [{"evidence_id": evidence.evidence_id, "quote": evidence.quote[:60]}],
                        }
                    ],
                }
            ).model_dump(mode="json")
        return AgentReply.model_validate(
            {
                "model": "fixture",
                "attempts": 1,
                "tokens_in": 10,
                "judgements": [
                    {
                        "claim_id": c.claim_id,
                        "status": self.status,
                        "confidence": 0 if self.status == "insufficient" else 0.8,
                        "reason": "Attributed transport fixture judgement",
                        "evidence_ids": [] if self.status == "insufficient" else c.evidence_ids,
                        "support": []
                        if self.status == "insufficient"
                        else [{"evidence_id": evidence.evidence_id, "quote": evidence.quote[:60]}],
                    }
                    for c in v.claims
                ],
            }
        ).model_dump(mode="json")


class CheckService:
    def __init__(self, models: Models):
        self.critic = Critic(models)

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        return self.critic.execute(AgentRequest.model_validate(body)).model_dump(mode="json")


def debate() -> DebateRequest:
    v = value()
    return DebateRequest(profile=v.profile, topic=v.topic, evidence=v.evidence, token_allowance=RESERVATION)


def test_three_roles_complete_one_bounded_round_without_verdict() -> None:
    models = Models()
    result = Ideation(models, CheckService(models)).execute(debate())
    assert result.debate_rounds == 1 and len(result.hypotheses) == 1
    assert [a["agent"] for a in result.agents] == ["ideator", "gap-analyst", "skeptic"]
    assert models.calls == ["ideate", "critique", "critique"]
    assert result.tokens_in == 40 and not result.dropped
    assert "verdict" not in result.model_dump()


@pytest.mark.parametrize("status", ["contradicted", "insufficient"])
def test_only_contradicted_ideas_are_dropped_and_unverified_ones_are_withheld(status: str) -> None:
    models = Models(status)
    result = Ideation(models, CheckService(models)).execute(debate())
    assert not result.hypotheses and len(models.calls) == 2
    assert len(result.dropped) == int(status == "contradicted")
    assert result.missing


def test_missing_approval_and_empty_evidence_never_call_model() -> None:
    models = Models()
    worker = Ideation(models, CheckService(models))
    v = debate().model_copy(update={"token_allowance": RESERVATION - 1})
    with pytest.raises(HTTPException, match="Supervisor"):
        worker.execute(v)
    assert worker.execute(v.model_copy(update={"evidence": []})).missing
    assert not models.calls


def test_tool_timeout_withholds_hypotheses() -> None:
    models = Models(failure=True)
    result = Ideation(models, CheckService(models)).execute(debate())
    assert not result.hypotheses and result.missing


def test_critic_rejects_missing_claims_from_dependency() -> None:
    class Missing(Models):
        def call(self, *args: Any, **kwargs: Any) -> Any:
            return AgentReply(model="fixture", attempts=1).model_dump(mode="json")

    result = Critic(Missing()).execute(value("critique"))
    assert result.error and not result.judgements
