"""The guide's JSON contracts, with explicit abstention and evidence identity."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

ScoreValue = Annotated[float, Field(ge=0, le=5, allow_inf_nan=False, strict=True)]
Confidence = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, validate_assignment=True)


class Dimension(StrEnum):
    DEMAND = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


class Goal(StrEnum):
    STARTUP = "startup"
    PORTFOLIO = "portfolio"
    COURSE = "course_project"


class Decision(StrEnum):
    GO = "GO"
    PIVOT = "PIVOT"
    NO_GO = "NO-GO"
    INSUFFICIENT = "INSUFFICIENT_EVIDENCE"


class ProfileInput(Contract):
    skills: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(max_length=30)
    hours_per_week: Annotated[float, Field(gt=0, le=168, allow_inf_nan=False)]
    weeks_available: Annotated[int, Field(ge=1, le=104)]
    team_size: Annotated[int, Field(ge=1, le=20)]
    compute: Literal["laptop", "free_gpu", "paid"]
    goal: Goal
    interests: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=20)

    @property
    def available_hours(self) -> float:
        """Hours are per member; effort is expressed in total person-hours."""
        return self.hours_per_week * self.weeks_available * self.team_size


class Profile(ProfileInput):
    user_id: str
    version: Annotated[int, Field(ge=1)] = 1


class IdeaCard(Contract):
    id: str
    name: Annotated[str, Field(min_length=1, max_length=240)]
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
    problem: str
    customer: str
    niche_tags: list[str]
    stage: str = "unknown"
    funding_usd: NonNegative | None = None
    source: str
    url: HttpUrl
    published_at: datetime | None = None
    fetched_at: datetime
    text: Annotated[str, Field(min_length=1, max_length=100000)]
    independent_source: str
    synthetic: bool = False


class Evidence(Contract):
    evidence_id: str
    card_id: str
    quote: Annotated[str, Field(min_length=1, max_length=12000)]
    source: str
    url: HttpUrl
    retrieved_at: datetime
    independent_source: str
    synthetic: bool = False


class DimensionScore(Contract):
    dimension: Dimension
    score: ScoreValue | None
    confidence: Confidence
    evidence_ids: list[str] = Field(max_length=50)
    features: dict[str, Any] = Field(default_factory=dict)
    reason: Annotated[str, Field(min_length=1, max_length=4000)]
    rubric_version: str
    model: str

    @model_validator(mode="after")
    def supported_or_abstained(self) -> "DimensionScore":
        if self.score is not None and not self.evidence_ids:
            raise ValueError("A score must cite evidence; otherwise abstain with score=null")
        if self.score is None and self.confidence != 0:
            raise ValueError("Abstentions must have zero confidence")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("Repeated citation IDs are not independent evidence")
        return self


class IdeaInput(Contract):
    title: Annotated[str, Field(min_length=3, max_length=240)]
    text: Annotated[str, Field(min_length=10, max_length=12000)]
    niche: Annotated[str, Field(max_length=120)] = "general"
    target_customer: Annotated[str, Field(min_length=2, max_length=400)] | None = None
    estimated_hours: NonNegative | None = None


class GateFacts(Contract):
    estimated_hours: NonNegative | None = None
    legal_safety_blocker: str | None = None
    duplicate_product: str | None = None
    duplicate_evidence_ids: list[str] = Field(default_factory=list)


class VerdictInput(Contract):
    idea_id: str
    version: Annotated[int, Field(ge=1)] = 1
    run_id: str
    profile: Profile
    evidence: list[Evidence]
    scores: list[DimensionScore]
    facts: GateFacts

    @model_validator(mode="after")
    def references_are_real(self) -> "VerdictInput":
        evidence_ids = [e.evidence_id for e in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("Evidence IDs must be unique")
        dimensions = [s.dimension for s in self.scores]
        if len(dimensions) != len(set(dimensions)):
            raise ValueError("Each dimension may be scored only once")
        known = set(evidence_ids)
        cited = {identifier for s in self.scores for identifier in s.evidence_ids}
        cited.update(self.facts.duplicate_evidence_ids)
        if not cited <= known:
            raise ValueError("Unknown evidence IDs cannot support a score or duplicate claim")
        if self.facts.duplicate_product and not self.facts.duplicate_evidence_ids:
            raise ValueError("A duplicate-product claim must cite a retrieved evidence item")
        return self


class GateResult(Contract):
    status: Literal["pass", "fail", "unknown", "not_checked"]
    reason: str


class SensitivityCase(Contract):
    parameter: str
    delta: float
    score: float
    verdict: Decision


class Verdict(Contract):
    idea_id: str
    version: int
    run_id: str
    verdict: Decision
    stability: Literal["STABLE", "BORDERLINE"]
    score: float | None
    confidence: Confidence
    gates: dict[str, GateResult]
    weights: dict[Dimension, float]
    thresholds: dict[str, float]
    scores: list[DimensionScore]
    evidence: list[Evidence] = Field(default_factory=list)
    weakest_dimension: Dimension | None
    missing: list[str]
    explanation: str
    sensitivity: list[SensitivityCase]
    what_would_make_go: list[dict[str, Any]]
    versions: dict[str, str]
    synthetic: bool = False


class RunEvent(Contract):
    run_id: str
    sequence: Annotated[int, Field(ge=1)]
    kind: Literal["state", "agent", "tool", "spend", "clarification", "approval", "result", "error", "cache"]
    agent: str
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    cost_usd: NonNegative = 0
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TraceRecord(Contract):
    run_id: str
    step_id: int
    parent_step: int | None = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = None
    input: dict[str, Any]
    output: dict[str, Any]
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: NonNegative = 0
    latency_ms: NonNegative = 0
    retries: int = Field(default=0, ge=0)
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
