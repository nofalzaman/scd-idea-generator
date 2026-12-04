"""Recorded service-call replay only. No network client or model is constructed."""

import argparse
import copy
import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from services.agentops.records import TraceRecord


def same_json(left: Any, right: Any) -> bool:
    """Compare canonical JSON without Python's boolean/number equality coercion."""
    try:
        return json.dumps(left, sort_keys=True, separators=(",", ":"), allow_nan=False) == json.dumps(
            right, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError):
        return False


class RecordedService:
    def __init__(self, records: list[TraceRecord], tool: str):
        # One bundle must represent one owner/run; mixing runs could replay somebody else's data.
        if len({(r.user_id, r.run_id) for r in records}) > 1:
            raise ValueError("Replay requires one owner/run")
        self.records = sorted(
            [r for r in records if r.tool == tool and r.kind in ("tool_call", "llm_call")],
            key=lambda r: r.step_id,
        )
        if len({r.step_id for r in self.records}) != len(self.records):
            raise ValueError("Duplicate recorded step")
        self.position = 0

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if self.position >= len(self.records):
            raise ValueError("No recorded call remains; live fallback is forbidden")
        record = self.records[self.position]
        expected = {"method": method, "path": path, "body": body, "params": params}
        if record.redacted or not same_json(record.input, expected):
            raise ValueError("Redacted or mismatched recorded request cannot be replayed")
        self.position += 1
        if record.error in ("timeout", "unavailable", "rejected", "exception"):
            code = {"timeout": 504, "unavailable": 503, "rejected": 422, "exception": 502}[record.error]
            raise HTTPException(code, f"Recorded {record.error}")
        return copy.deepcopy(record.output)

    def assert_consumed(self) -> None:
        if self.position != len(self.records):
            raise ValueError("Replay left recorded calls unused")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--calls", type=Path, required=True)
    parser.add_argument("--tool", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = [
        TraceRecord.model_validate_json(line)
        for line in args.trace.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    service = RecordedService(rows, args.tool)
    calls = json.loads(args.calls.read_text(encoding="utf-8"))
    outcomes = []
    for call in calls:
        try:
            outcomes.append({"output": service.call(**call), "error": None})
        except HTTPException as error:
            outcomes.append({"output": None, "error": error.detail, "status": error.status_code})
    service.assert_consumed()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            {"scope": "Recorded service calls only; no live agent/model execution", "outcomes": outcomes},
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
