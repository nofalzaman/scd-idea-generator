"""Execute the Validate supervisor offline, substituting recorded dependency calls."""

import argparse
import copy
import json
import subprocess
from pathlib import Path
from typing import Any

from services.agentops.records import TraceRecord, scrub
from services.agentops.replay import RecordedService
from services.orchestrator.real import ValidateWorkflow
from shared.application import EventInput, RunSnapshot, RunUpdate


class ReplayStore:
    def __init__(self, run: dict[str, Any]):
        self.run = copy.deepcopy(run)
        self.events: list[dict[str, Any]] = []
        self.mismatch = False

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if params != {"user_id": self.run["user_id"]}:
            self.mismatch = True
            raise ValueError("Replay store owner mismatch")
        if method == "PUT" and path == f"/runs/{self.run['run_id']}":
            value = RunUpdate.model_validate(body).model_dump(mode="json")
            if value.pop("expected_status") != self.run["status"]:
                self.mismatch = True
                raise ValueError("Replay store state mismatch")
            self.run.update(value)
            return copy.deepcopy(self.run)
        if method == "POST" and path == f"/runs/{self.run['run_id']}/events":
            value = EventInput.model_validate(body).model_dump(mode="json")
            self.events.append(value)
            return {**value, "sequence": len(self.events)}
        self.mismatch = True
        raise ValueError("Replay store received an unsupported operation")


class StrictRecordedService(RecordedService):
    mismatch = False

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            return super().call(method, path, body, params)
        except ValueError:
            self.mismatch = True
            raise


def replay(
    initial: dict[str, Any],
    records: list[TraceRecord],
    expected: dict[str, Any],
    token_budget: int = 80000,
    hard_token_limit: int = 200000,
) -> dict[str, Any]:
    run = RunSnapshot.model_validate(initial).model_dump(mode="json")
    if run["status"] != "QUEUED" or run["input"]["kind"] != "validate" or run["pending"]:
        raise ValueError("Only a fresh, uninterrupted uncached Validate run is supported")
    if scrub(run)[1]:
        raise ValueError("Structured credentials cannot enter a replay bundle")
    if any((r.user_id, r.run_id) != (run["user_id"], run["run_id"]) for r in records):
        raise ValueError("Trace and initial run owners/identifiers must match")
    if len({r.step_id for r in records}) != len(records):
        raise ValueError("Trace step IDs must be unique across the run")
    if not 1 <= token_budget <= hard_token_limit <= 2000000:
        raise ValueError("Invalid recorded budget bounds")
    tools = ("kb", "validators", "verdict")
    if any(r.kind == "tool_call" and r.tool not in tools for r in records):
        raise ValueError("Unsupported dependency in Validate trace")
    if any(r.redacted for r in records):
        raise ValueError("Redacted traces cannot establish exact replay")
    store = ReplayStore(run)
    services = {name: StrictRecordedService(records, name) for name in tools}
    flow = ValidateWorkflow(
        store,
        services["verdict"],
        services["kb"],
        services["validators"],
        token_budget=token_budget,
        hard_token_limit=hard_token_limit,
    )
    flow.execute(run)
    for service in services.values():
        if service.mismatch:
            raise ValueError("Supervisor issued a mismatched or unrecorded dependency call")
        service.assert_consumed()
    if store.mismatch:
        raise ValueError("Supervisor issued a mismatched store operation")
    actual = {key: store.run.get(key) for key in ("status", "result", "error")}
    if actual["status"] not in ("SUCCEEDED", "FAILED"):
        raise ValueError("Paused/cached or multi-action runs need a separate replay implementation")
    if set(expected) != set(actual):
        raise ValueError("Expected outcome must explicitly include status, result and error")
    return {
        "scope": "Real Validate supervisor, recorded dependencies, in-memory store; no model re-execution",
        "matches_expected": actual == expected,
        "actual": actual,
        "event_kinds": [e["kind"] for e in store.events],
        "dependency_calls": {name: len(service.records) for name, service in services.items()},
        "excluded": ["Redis cache", "Discover", "approval/clarification continuations", "model execution"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.bundle.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Choose a new output and a bundle no larger than 10 MiB")
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if bundle["source_commit"] != commit:
        raise ValueError("Replay requires the captured source commit; do not assume another version matches")
    if subprocess.check_output(
        [
            "git",
            "status",
            "--porcelain",
            "--untracked-files=no",
            "--",
            "shared",
            "services",
            "jobs",
            "config",
            "rubrics",
        ],
        text=True,
    ).strip():
        raise ValueError("Replay source must match the committed implementation")
    result = replay(
        bundle["initial"],
        [TraceRecord.model_validate(r) for r in bundle["records"]],
        bundle["expected"],
        bundle["token_budget"],
        bundle["hard_token_limit"],
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"source_commit": commit, **result}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matches_expected": result["matches_expected"], "scope": result["scope"]}))
    if not result["matches_expected"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
