"""Execute the Validate supervisor offline, substituting recorded dependency calls."""

import argparse
import copy
import json
import subprocess
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pydantic import AwareDatetime

from services.agentops.cache_replay import CacheRecording, RecordedCache
from services.agentops.records import TraceRecord, scrub
from services.agentops.replay import RecordedService, same_json
from services.orchestrator.real import ValidateWorkflow
from shared.application import ApprovalInput, ClarificationInput, EventInput, RunSnapshot, RunUpdate
from shared.contracts import Contract


class ReplayAction(Contract):
    at: AwareDatetime
    response: dict[str, Any] | None = None


def execute_actions(flow: ValidateWorkflow, store: "ReplayStore", actions: list[ReplayAction]) -> None:
    if not 1 <= len(actions) <= 8 or actions[0].response is not None:
        raise ValueError("Record one initial action and at most seven decision continuations")
    if any(right.at < left.at for left, right in zip(actions, actions[1:], strict=False)):
        raise ValueError("Recorded decision times must not go backwards")
    if actions[0].at < datetime.fromisoformat(store.run["created_at"]):
        raise ValueError("Recorded execution cannot precede run creation")
    for index, action in enumerate(actions):
        response = action.response
        if index:
            status = store.run["status"]
            if status == "WAITING_APPROVAL":
                response = ApprovalInput.model_validate(response).model_dump(mode="json")
            elif status == "WAITING_CLARIFICATION":
                response = ClarificationInput.model_validate(response).model_dump(
                    mode="json", exclude_none=True
                )
            else:
                raise ValueError("Extra decision action after a non-paused state")
        # Only this offline supervisor invocation sees the recorded wall clock. No live approval is sent.
        with patch("services.orchestrator.real.datetime", wraps=datetime) as clock:
            clock.now.return_value = action.at
            flow.execute(copy.deepcopy(store.run), response)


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
    actions: list[ReplayAction] | None = None,
    cache_recording: CacheRecording | None = None,
) -> dict[str, Any]:
    run = RunSnapshot.model_validate(initial).model_dump(mode="json")
    if (
        run["status"] != "QUEUED"
        or run["input"]["kind"] != "validate"
        or run["pending"]
        or run["input"].get("origin")
    ):
        raise ValueError("Only a fresh Validate run is supported")
    if run["input"]["user_id"] != run["user_id"]:
        raise ValueError("Initial run and profile owners must match")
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
    cache = RecordedCache(cache_recording) if cache_recording is not None else None
    if cache_recording is not None and (cache_recording.user_id, cache_recording.run_id) != (
        run["user_id"],
        run["run_id"],
    ):
        raise ValueError("Cache recording owner/run must match the initial run")
    services = {name: StrictRecordedService(records, name) for name in tools}
    flow = ValidateWorkflow(
        store,
        services["verdict"],
        services["kb"],
        services["validators"],
        token_budget=token_budget,
        hard_token_limit=hard_token_limit,
        cache=cache,
    )
    # Substitute the captured identity result, including unavailable identity, rather than call live metadata.
    with patch("services.orchestrator.real.identity", cache.identity) if cache else nullcontext():
        if actions is None:
            flow.execute(run)
        else:
            execute_actions(flow, store, actions)
    if cache is not None:
        cache.assert_consumed()
    for service in services.values():
        if service.mismatch:
            raise ValueError("Supervisor issued a mismatched or unrecorded dependency call")
        service.assert_consumed()
    if store.mismatch:
        raise ValueError("Supervisor issued a mismatched store operation")
    actual = {key: store.run.get(key) for key in ("status", "result", "error")}
    if actual["status"] not in ("SUCCEEDED", "FAILED", "DECLINED", "TIMED_OUT"):
        raise ValueError("Recorded decisions must complete the paused run")
    if set(expected) != set(actual):
        raise ValueError("Expected outcome must explicitly include status, result and error")
    return {
        "scope": "Real Validate supervisor, recorded dependencies, in-memory store; no model re-execution",
        "matches_expected": same_json(actual, expected),
        "actual": actual,
        "event_kinds": [e["kind"] for e in store.events],
        "dependency_calls": {name: len(service.records) for name, service in services.items()},
        "actions_replayed": len(actions) if actions is not None else 1,
        "cache_operations_replayed": cache.position if cache else 0,
        "cache_identities_replayed": cache.identity_position if cache else 0,
        "excluded": [
            "Live Redis and TTL expiry",
            "Discover",
            "what-if/challenge entry points",
            "model execution",
        ],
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
        [ReplayAction.model_validate(action) for action in bundle["actions"]]
        if "actions" in bundle
        else None,
        CacheRecording.model_validate(bundle["cache_recording"]) if "cache_recording" in bundle else None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"source_commit": commit, **result}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"matches_expected": result["matches_expected"], "scope": result["scope"]}))
    if not result["matches_expected"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
