"""Conservative spending reservations, separate from observed provider billing."""

import hashlib
import hmac
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator

from shared.scoring import ScoreRequest

Money = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=6, allow_inf_nan=False)]
Rate = Annotated[Decimal, Field(ge=0, le=1000, decimal_places=6, allow_inf_nan=False)]


class BudgetDenied(ValueError):
    pass


class BudgetUnavailable(BudgetDenied):
    pass


class HostedPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    enabled: Literal[True]
    version: str = Field(min_length=1, max_length=80)
    model: str = Field(pattern=r"^gemini-[a-zA-Z0-9.\-]+$")
    tier: Literal["free", "paid"]
    pricing_reference: HttpUrl
    verified_by: str = Field(min_length=3, max_length=100)
    verified_at: AwareDatetime
    expires_at: AwareDatetime
    model_max_input_tokens: int = Field(strict=True, ge=1, le=2_000_000)
    model_max_thinking_tokens: int = Field(strict=True, ge=0, le=2_000_000)
    max_output_tokens: Literal[700]
    provider_attempts: Literal[2]
    input_usd_per_million: Rate
    output_usd_per_million: Rate
    daily_usd_limit: Money
    idea_usd_limit: Money
    daily_request_limit: int = Field(strict=True, ge=1, le=10000)
    idea_request_limit: int = Field(strict=True, ge=1, le=100)

    @model_validator(mode="after")
    def declared_policy(self) -> "HostedPolicy":
        if self.pricing_reference.host not in ("ai.google.dev", "aistudio.google.com"):
            raise ValueError("Use the official provider pricing reference")
        if not self.verified_at < self.expires_at <= self.verified_at + timedelta(days=30):
            raise ValueError("Policy validity is bounded to thirty days")
        zero = self.input_usd_per_million == self.output_usd_per_million == 0
        if (self.tier == "free") != zero:
            raise ValueError("Zero rates require an explicitly verified free tier")
        return self

    def check(self, model: str, now: datetime) -> None:
        if now.utcoffset() is None:
            raise BudgetUnavailable("Budget checks require an aware reference time")
        if model != self.model or not self.verified_at <= now < self.expires_at:
            raise BudgetUnavailable("Hosted model/pricing policy is unavailable or expired")

    def reservation_micro(self) -> int:
        # Reserve the declared FULL input envelope, never a characters/4 guess.
        cost = self.provider_attempts * (
            self.model_max_input_tokens * self.input_usd_per_million
            + (self.max_output_tokens + self.model_max_thinking_tokens) * self.output_usd_per_million
        )
        return int(cost.to_integral_value(rounding=ROUND_CEILING))

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate policy field")
        result[key] = value
    return result


def load_policy(path: Path, model: str, now: datetime) -> HostedPolicy:
    try:
        if path.stat().st_size > 32768:
            raise ValueError("Policy too large")
        policy = HostedPolicy.model_validate(
            json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)
        )
        policy.check(model, now)
        return policy
    except (OSError, ValueError):
        raise BudgetUnavailable("Hosted spending policy is missing, disabled, invalid or expired") from None


def reserve(
    path: Path, policy: HostedPolicy, value: ScoreRequest, secret: str, now: datetime | None = None
) -> dict[str, str | int]:
    now = now or datetime.now(UTC)
    policy.check(policy.model, now)
    if not secret:
        raise BudgetUnavailable("Budget scope authentication is unavailable")
    body = json.dumps(
        {"profile": value.profile.model_dump(mode="json"), "idea": value.idea.model_dump(mode="json")},
        sort_keys=True,
    ).encode()
    scope = "idea:" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    day = "day:" + now.astimezone(UTC).date().isoformat()
    amount = policy.reservation_micro()
    buckets = (
        (day, int(policy.daily_usd_limit * 1_000_000), policy.daily_request_limit),
        (scope, int(policy.idea_usd_limit * 1_000_000), policy.idea_request_limit),
    )
    try:
        with sqlite3.connect(path, timeout=10, isolation_level=None) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS hosted_budget_v1 "
                "(bucket TEXT PRIMARY KEY, reserved_micro INTEGER NOT NULL, requests INTEGER NOT NULL)"
            )
            db.execute("BEGIN IMMEDIATE")
            for bucket, cap, requests in buckets:
                row = db.execute(
                    "SELECT reserved_micro, requests FROM hosted_budget_v1 WHERE bucket=?", (bucket,)
                ).fetchone()
                used, count = row if row else (0, 0)
                if type(used) is not int or type(count) is not int or used < 0 or count < 0:
                    raise BudgetUnavailable("Hosted spending ledger is invalid")
                if used + amount > cap or count + 1 > requests:
                    raise BudgetDenied("Hosted spending or request allowance exhausted")
            for bucket, _, _ in buckets:
                db.execute(
                    "INSERT INTO hosted_budget_v1 VALUES (?, ?, 1) ON CONFLICT(bucket) DO UPDATE SET "
                    "reserved_micro=reserved_micro+excluded.reserved_micro, requests=requests+1",
                    (bucket, amount),
                )
            db.execute("COMMIT")
    except (sqlite3.Error, OSError):
        raise BudgetUnavailable("Hosted spending ledger unavailable; no provider call authorized") from None
    return {
        "kind": "conservative_reservation_not_billing",
        "policy_digest": policy.digest(),
        "reserved_usd": str(Decimal(amount) / 1_000_000),
        "reserved_provider_attempts": policy.provider_attempts,
        "utc_day": now.astimezone(UTC).date().isoformat(),
    }
