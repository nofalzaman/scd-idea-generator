"""M9/M10 contracts. Only deterministic M11 may produce a verdict."""

from typing import Any, Literal

from pydantic import Field, model_validator

from shared.contracts import Contract, Dimension, DimensionScore, Evidence, IdeaInput, Profile

Role = Literal["demand", "competition", "feasibility", "risk"]
ROLES: dict[str, tuple[Dimension, ...]] = {
    "demand": (Dimension.DEMAND,),
    "competition": (Dimension.COMPETITION, Dimension.DIFFERENTIATION),
    "feasibility": (Dimension.FEASIBILITY, Dimension.LEARNING),
    "risk": (Dimension.RISK,),
}


class ScoreRequest(Contract):
    role: Role
    idea: IdeaInput
    profile: Profile
    evidence: list[Evidence] = Field(max_length=12)
    features: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_real_evidence(self) -> "ScoreRequest":
        ids = [e.evidence_id for e in self.evidence]
        if len(ids) != len(set(ids)) or any(e.synthetic for e in self.evidence):
            raise ValueError("Real scoring requires distinct, non-synthetic evidence IDs")
        return self


class ScoreReply(Contract):
    scores: list[DimensionScore]
    attempts: int = Field(ge=0, le=4)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0, ge=0, allow_inf_nan=False)
    # Keep the legacy numeric carrier compatible; false means its value is not a bill measurement.
    cost_measured: bool = False
    fallback: Literal["not_needed", "unavailable", "used"] = "not_needed"
    error: str | None = None
    validation_errors: list[str] = Field(default_factory=list, max_length=2)
    call_history: list[dict[str, Any]] = Field(default_factory=list, max_length=4)


def abstain(value: ScoreRequest, reason: str, model: str = "unavailable") -> list[DimensionScore]:
    return [
        DimensionScore(
            dimension=dimension,
            score=None,
            confidence=0,
            evidence_ids=[],
            features=value.features,
            reason=reason,
            rubric_version=f"{dimension.value}@v1",
            model=model,
        )
        for dimension in ROLES[value.role]
    ]


def validate_scores(value: ScoreRequest, scores: list[DimensionScore]) -> None:
    if {s.dimension for s in scores} != set(ROLES[value.role]) or len(scores) != len(ROLES[value.role]):
        raise ValueError("Scorer must return exactly its assigned dimensions")
    known = {e.evidence_id for e in value.evidence}
    for score in scores:
        if not set(score.evidence_ids) <= known:
            raise ValueError("Unknown evidence IDs cannot support a score")
        if score.rubric_version != f"{score.dimension.value}@v1":
            raise ValueError("Unregistered rubric version")
