"""Immutable scoring snapshots and authenticated student revision requests."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from shared.contracts import Contract, Dimension, DimensionScore, IdeaInput, VerdictInput

RunIdentifier = Annotated[str, Field(pattern=r"^run_[0-9a-f]{32,64}$", max_length=100)]


class ChallengePayload(Contract):
    dimension: Dimension
    objection: str = Field(min_length=10, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_references(self) -> "ChallengePayload":
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("Challenge citations must be distinct")
        return self


class ChallengeInput(ChallengePayload):
    base_run_id: RunIdentifier


class WhatIfInput(Contract):
    base_run_id: RunIdentifier
    idea: IdeaInput


class RevisionOrigin(Contract):
    action: Literal["whatif", "challenge"]
    base_run_id: RunIdentifier
    challenge: ChallengePayload | None = None

    @model_validator(mode="after")
    def action_payload(self) -> "RevisionOrigin":
        if (self.action == "challenge") != (self.challenge is not None):
            raise ValueError("Only challenge revisions require an objection")
        return self


class AcceptedObjection(Contract):
    id: str
    dimension: Dimension
    evidence_ids: list[str] = Field(min_length=1, max_length=8)
    objection: str
    supported: Literal[True] = True


class ChallengeOutcome(Contract):
    status: Literal["accepted", "defended", "unverified", "already_applied"]
    dimension: Dimension
    objection: str
    reason: str
    evidence_ids: list[str]


class ScoredEvaluation(Contract):
    idea: IdeaInput
    input: VerdictInput
    original_scores: list[DimensionScore]
    accepted_objections: list[AcceptedObjection] = Field(default_factory=list, max_length=30)
    challenge: ChallengeOutcome | None = None

    @model_validator(mode="after")
    def original_references(self) -> "ScoredEvaluation":
        if self.idea.estimated_hours != self.input.facts.estimated_hours:
            raise ValueError("Effective effort must match the evaluated gate fact")
        VerdictInput.model_validate({**self.input.model_dump(), "scores": self.original_scores})
        known = {e.evidence_id for e in self.input.evidence}
        if any(not set(o.evidence_ids) <= known for o in self.accepted_objections):
            raise ValueError("Accepted objections require known evidence")
        if len({o.id for o in self.accepted_objections}) != len(self.accepted_objections):
            raise ValueError("Accepted objection IDs must be unique")
        return self


class ChallengeEvaluation(Contract):
    baseline: VerdictInput
    objections: list[AcceptedObjection] = Field(max_length=30)
