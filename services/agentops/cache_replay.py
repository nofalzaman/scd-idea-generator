"""Bounded cache observations for offline replay, never a live Redis client."""

import copy
import json
from typing import Any, Literal

from pydantic import ConfigDict, Field, JsonValue, model_validator

from services.agentops.records import scrub
from services.agentops.replay import same_json
from shared.contracts import Contract


class CacheOperation(Contract):
    model_config = ConfigDict(str_strip_whitespace=False, strict=True)
    method: Literal["get", "put"]
    key: str = Field(pattern=r"^idea-validator:(retrieval|scores|verdict):[0-9a-f]{64}$")
    value: dict[str, JsonValue] | None = None
    ttl: int | None = Field(default=None, ge=1, le=86400)
    failed: bool = False

    @model_validator(mode="after")
    def exact_shape(self) -> "CacheOperation":
        if self.method == "get" and (self.ttl is not None or (self.failed and self.value is not None)):
            raise ValueError("A get records only its returned value or failure")
        if self.method == "put" and (self.value is None or self.ttl is None):
            raise ValueError("A put needs its exact value and TTL argument")
        if scrub(self.value)[1]:
            raise ValueError("Structured credentials cannot enter a cache recording")
        if len(json.dumps(self.model_dump(mode="python"), allow_nan=False).encode()) > 65536:
            raise ValueError("Cache observation exceeds 64 KiB; never truncate")
        return self


class CacheRecording(Contract):
    model_config = ConfigDict(str_strip_whitespace=False, strict=True)
    user_id: str
    run_id: str
    identities: list[dict[str, JsonValue] | None] = Field(max_length=8)
    operations: list[CacheOperation] = Field(max_length=100)

    @model_validator(mode="after")
    def safe_identities(self) -> "CacheRecording":
        for value in self.identities:
            if scrub(value)[1] or len(json.dumps(value, allow_nan=False).encode()) > 65536:
                raise ValueError("Identity must be bounded and contain no structured credentials")
        return self


class RecordedCache:
    def __init__(self, recording: CacheRecording):
        self.recording = recording.model_copy(deep=True)
        self.position = 0
        self.identity_position = 0
        self.mismatch = False

    def identity(self, *services: Any) -> dict[str, Any] | None:
        if self.identity_position >= len(self.recording.identities):
            self.mismatch = True
            raise ValueError("Unrecorded cache identity read")
        value = self.recording.identities[self.identity_position]
        self.identity_position += 1
        return copy.deepcopy(value)

    def operation(
        self, method: str, key: str, value: dict[str, Any] | None = None, ttl: int | None = None
    ) -> CacheOperation:
        if self.position >= len(self.recording.operations):
            self.mismatch = True
            raise ValueError("Unrecorded cache operation")
        observed = self.recording.operations[self.position]
        if (observed.method, observed.key) != (method, key) or (
            method == "put" and (not same_json(observed.value, value) or observed.ttl != ttl)
        ):
            self.mismatch = True
            raise ValueError("Mismatched cache key, value, TTL or operation order")
        self.position += 1
        if observed.failed:
            raise RuntimeError("Recorded cache unavailability")
        return observed

    def get(self, key: str) -> dict[str, Any] | None:
        return copy.deepcopy(self.operation("get", key).value)

    def put(self, key: str, value: dict[str, Any], ttl: int) -> None:
        self.operation("put", key, value, ttl)

    def assert_consumed(self) -> None:
        if self.mismatch:
            raise ValueError("Supervisor issued a mismatched or unrecorded cache operation")
        if self.position != len(self.recording.operations) or self.identity_position != len(
            self.recording.identities
        ):
            raise ValueError("Replay left cache operations or identity observations unused")
