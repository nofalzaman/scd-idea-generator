"""Application/persistence contracts used only between authenticated services."""

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import ConfigDict, Field, field_validator, model_validator

from shared.contracts import Contract, IdeaInput, Profile, Verdict
from shared.discovery import DiscoveryResult
from shared.revisions import RevisionOrigin, ScoredEvaluation

Status = Literal[
    "QUEUED",
    "RUNNING",
    "WAITING_CLARIFICATION",
    "WAITING_APPROVAL",
    "SUCCEEDED",
    "DECLINED",
    "FAILED",
    "TIMED_OUT",
    "CANCELLED",
]
TERMINAL = {"SUCCEEDED", "DECLINED", "FAILED", "TIMED_OUT", "CANCELLED"}


class Credentials(Contract):
    model_config = ConfigDict(str_strip_whitespace=False)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128, repr=False)

    @field_validator("email")
    @classmethod
    def email_format(cls, value: str) -> str:
        value = value.strip().casefold()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("A valid email address is required")
        return value


class SessionToken(Contract):
    token: str = Field(min_length=20, max_length=200, repr=False)


class RunCreate(Contract):
    user_id: str
    profile: Profile
    idea: IdeaInput
    kind: Literal["validate", "discover"] = "validate"
    idea_id: str | None = None
    origin: RevisionOrigin | None = None
    request_id: str | None = Field(default=None, min_length=8, max_length=100)

    @model_validator(mode="after")
    def profile_owner(self) -> "RunCreate":
        if self.origin and (self.kind != "validate" or not self.idea_id):
            raise ValueError("Revisions require a Validate idea/version")
        if self.user_id != self.profile.user_id:
            raise ValueError("Run and profile owners differ")
        return self


class RunUpdate(Contract):
    status: Status
    expected_status: Status
    result: Verdict | None = None
    discovery: DiscoveryResult | None = None
    evaluation: ScoredEvaluation | None = None
    error: str | None = Field(default=None, max_length=1000)
    pending: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_completion(self) -> "RunUpdate":
        if self.evaluation is not None and (self.status != "SUCCEEDED" or self.result is None):
            raise ValueError("Evaluation snapshots require a completed verdict")
        if self.result is not None and self.discovery is not None:
            raise ValueError("A run cannot contain both a verdict and a discovery result")
        if self.status == "SUCCEEDED" and self.result is None and self.discovery is None:
            raise ValueError("Succeeded runs require a validated verdict or discovery result")
        if self.status != "SUCCEEDED" and (self.result is not None or self.discovery is not None):
            raise ValueError("Only succeeded runs can publish a final result")
        if self.status.startswith("WAITING_") and not self.pending:
            raise ValueError("Paused runs must specify the pending decision")
        return self


class EventInput(Contract):
    kind: Literal["state", "agent", "tool", "spend", "clarification", "approval", "result", "error", "cache"]
    agent: str
    message: str = Field(max_length=4000)
    data: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = Field(default=0, ge=0, allow_inf_nan=False)


class RunSnapshot(Contract):
    id: str
    run_id: str
    user_id: str
    idea_id: str
    version: int = Field(ge=1)
    status: Status
    input: RunCreate
    result: Verdict | None
    discovery: DiscoveryResult | None = None
    error: str | None
    pending: dict[str, Any] | None
    created_at: datetime


class StartRunReply(Contract):
    run_id: str
    idea_id: str | None = None
    status: Status
    mode: Literal["fixture", "real"]


class ClarificationInput(Contract):
    target_customer: str | None = Field(default=None, min_length=2, max_length=400)
    estimated_hours: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def has_answer(self) -> "ClarificationInput":
        if self.target_customer is None and self.estimated_hours is None:
            raise ValueError("Supply at least one answer")
        return self


class ApprovalInput(Contract):
    approved: bool = Field(strict=True)
