"""Explicit observations: missing measurements are null, never invented zeros."""

import json
import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, ConfigDict, Field, JsonValue, model_validator

from shared.contracts import Contract
from shared.revisions import RunIdentifier

Finite = Annotated[float, Field(ge=0, allow_inf_nan=False)]
UserIdentifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")]
PRIVATE = {
    "password",
    "authorization",
    "cookie",
    "setcookie",
    "apikey",
    "servicetoken",
    "accesstoken",
    "refreshtoken",
    "secret",
    "credentials",
    "token",
    "idtoken",
    "clientsecret",
    "xservicetoken",
    "xapikey",
}


def scrub(value: JsonValue) -> tuple[JsonValue, bool]:
    """Remove structured credentials; collectors must never capture auth endpoints/headers."""
    changed = False
    if isinstance(value, dict):
        result: dict[str, JsonValue] = {}
        for key, item in value.items():
            if re.sub(r"[^a-z]", "", key.casefold()) in PRIVATE:
                result[key] = "[REDACTED]"
                changed = True
            else:
                result[key], hidden = scrub(item)
                changed |= hidden
        return result, changed
    if isinstance(value, list):
        parts = [scrub(item) for item in value]
        return [part[0] for part in parts], any(part[1] for part in parts)
    return value, False


class TraceRecord(Contract):
    # Trace payloads are observations, not user form fields. Preserve exact prompt/request whitespace.
    model_config = ConfigDict(str_strip_whitespace=False)
    schema_version: Literal[1] = 1
    user_id: UserIdentifier
    run_id: RunIdentifier
    step_id: int = Field(ge=1, le=10000)
    parent_step: int | None = Field(default=None, ge=1, le=10000)
    agent: str = Field(min_length=1, max_length=100)
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = Field(default=None, max_length=100)
    input: JsonValue = None
    output: JsonValue = None
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    cost_usd: Finite | None = None
    latency_ms: Finite | None = None
    retries: int | None = Field(default=None, ge=0, le=10)
    model: str | None = Field(default=None, max_length=200)
    versions: dict[str, str] = Field(default_factory=dict, max_length=30)
    cache_hit: bool | None = None
    fallback: Literal["used", "unavailable", "not_needed"] | None = None
    approval: Literal["requested", "approved", "declined"] | None = None
    injection_blocked: bool | None = None
    error: Literal["timeout", "invalid_json", "unavailable", "rejected", "exception"] | None = None
    redacted: bool = False
    ts: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def bounded_record(self) -> "TraceRecord":
        if self.parent_step is not None and self.parent_step >= self.step_id:
            raise ValueError("Parent must precede this step")
        if self.kind in ("tool_call", "llm_call") and not self.tool:
            raise ValueError("Calls must identify their recorded tool/service")
        if len(json.dumps(self.model_dump(mode="json"), allow_nan=False).encode()) > 65536:
            raise ValueError("Trace record exceeds 64 KiB; use bounded source/prompt snapshots")
        return self


def sanitized(value: TraceRecord) -> TraceRecord:
    data = value.model_dump(mode="json")
    payload, changed = scrub(data)
    assert isinstance(payload, dict)
    payload["redacted"] = value.redacted or changed
    return TraceRecord.model_validate(payload)
