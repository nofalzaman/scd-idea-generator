"""Bounded model operations: hypotheses and attributed judgements, never verdicts."""

from typing import Literal

from pydantic import Field, model_validator

from shared.contracts import Confidence, Contract, Evidence, IdeaInput, Profile
from shared.guardrails import Support


class Hypothesis(Contract):
    idea: IdeaInput
    rationale: str = Field(min_length=12, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)
    support: list[Support] = Field(min_length=1, max_length=8)


class Claim(Contract):
    claim_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=3, max_length=2000)
    original_claim: str | None = Field(default=None, min_length=1, max_length=4000)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)


class Judgement(Contract):
    claim_id: str
    status: Literal["supported", "contradicted", "insufficient"]
    confidence: Confidence
    reason: str = Field(min_length=8, max_length=2000)
    evidence_ids: list[str] = Field(max_length=8)
    support: list[Support] = Field(max_length=8)


class AgentRequest(Contract):
    operation: Literal["ideate", "critique"]
    purpose: Literal["premise", "objection"] = "premise"
    profile: Profile
    topic: str = Field(min_length=2, max_length=1000)
    evidence: list[Evidence] = Field(max_length=24)
    claims: list[Claim] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def real_references(self) -> "AgentRequest":
        if self.purpose == "objection" and (
            self.operation != "critique" or any(not c.original_claim for c in self.claims)
        ):
            raise ValueError("Objection checking requires original scored claims")
        ids = [e.evidence_id for e in self.evidence]
        if len(ids) != len(set(ids)) or any(e.synthetic for e in self.evidence):
            raise ValueError("Agent operations require distinct real evidence")
        if len({c.claim_id for c in self.claims}) != len(self.claims):
            raise ValueError("Claim IDs must be unique")
        if any(not set(c.evidence_ids) <= set(ids) for c in self.claims):
            raise ValueError("Claims reference unknown evidence")
        if (self.operation == "critique") != bool(self.claims):
            raise ValueError("Only critique requires claims")
        return self


class Proposals(Contract):
    hypotheses: list[Hypothesis] = Field(max_length=3)


class Judgements(Contract):
    judgements: list[Judgement] = Field(max_length=3)


class AgentReply(Contract):
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=3)
    judgements: list[Judgement] = Field(default_factory=list, max_length=3)
    model: str
    prompt_version: str = "agents@v2"
    attempts: int = Field(ge=0, le=2)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    error: str | None = None
