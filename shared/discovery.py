"""Discover returns hypotheses linked to ordinary Validate runs, never model verdicts."""

from typing import Literal

from pydantic import Field, model_validator

from shared.contracts import Contract, Evidence, IdeaInput


class DiscoveryCandidate(Contract):
    idea: IdeaInput
    gap_evidence_ids: list[str] = Field(min_length=1, max_length=8)
    rationale: str = Field(min_length=8, max_length=2000)
    validation_run_id: str = Field(min_length=1, max_length=100)
    hypothesis: Literal[True] = True


class DroppedIdea(Contract):
    title: str = Field(min_length=3, max_length=240)
    reason: str = Field(min_length=8, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)


class DiscoveryResult(Contract):
    candidates: list[DiscoveryCandidate] = Field(max_length=3)
    evidence: list[Evidence] = Field(max_length=24)
    dropped: list[DroppedIdea] = Field(default_factory=list, max_length=9)
    debate_rounds: int = Field(ge=0, le=3)
    missing: list[str] = Field(default_factory=list, max_length=30)
    ranking: str = "Completed candidates ranked by deterministic verdict score; abstentions last"

    @model_validator(mode="after")
    def grounded_references(self) -> "DiscoveryResult":
        ids = [e.evidence_id for e in self.evidence]
        if len(ids) != len(set(ids)) or any(e.synthetic for e in self.evidence):
            raise ValueError("Discover needs distinct real evidence")
        cited = {i for c in self.candidates for i in c.gap_evidence_ids}
        cited.update(i for d in self.dropped for i in d.evidence_ids)
        if not cited <= set(ids):
            raise ValueError("Discovery references unknown evidence")
        children = [c.validation_run_id for c in self.candidates]
        if len(children) != len(set(children)):
            raise ValueError("Each candidate needs its own validation run")
        if not self.candidates and not self.missing:
            raise ValueError("Empty discovery must explain missing evidence")
        return self
