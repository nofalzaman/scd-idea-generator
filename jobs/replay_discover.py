"""Offline Discover parent/child replay from fresh owner-scoped dependency recordings."""

import argparse
import copy
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import TypeAdapter

from jobs.replay_validate import ReplayAction, ReplayStore
from services.agentops.records import TraceRecord, scrub
from services.agentops.replay import same_json
from services.orchestrator.discover import DiscoverWorkflow
from services.orchestrator.real import ValidateWorkflow
from shared.application import TERMINAL, ApprovalInput, ClarificationInput, RunCreate, RunSnapshot, RunUpdate
from shared.revisions import RunIdentifier

TOOLS = ("kb", "validators", "verdict", "ideation")
ERRORS = {"timeout": 504, "unavailable": 503, "rejected": 422, "exception": 502}


def fresh(snapshot: dict[str, Any], kind: str) -> dict[str, Any]:
    run = RunSnapshot.model_validate(snapshot).model_dump(mode="json")
    TypeAdapter(RunIdentifier).validate_python(run["run_id"])
    if run["id"] != run["run_id"]:
        raise ValueError("Run snapshot identifiers must agree")
    if run["input"]["user_id"] != run["user_id"]:
        raise ValueError("Snapshot and input owners must match")
    if (
        run["status"] != "QUEUED"
        or run["input"]["kind"] != kind
        or run["pending"]
        or run["result"] is not None
        or run["discovery"] is not None
        or run["error"] is not None
        or run["input"].get("origin")
        or scrub(run)[1]
    ):
        raise ValueError("Fresh, credential-free run snapshots without revisions are required")
    return run


class DiscoveryStore:
    def __init__(self, initial: dict[str, Any], children: list[dict[str, Any]]):
        self.parent = fresh(initial, "discover")
        self.owner = self.parent["user_id"]
        self.stores = {self.parent["run_id"]: ReplayStore(self.parent)}
        self.children = [fresh(child, "validate") for child in children]
        ids = [self.parent["run_id"], *(r["run_id"] for r in self.children)]
        if len(children) > 3 or len(set(ids)) != len(ids):
            raise ValueError("At most three distinct child snapshots are supported")
        for index, child in enumerate(self.children):
            if (
                child["user_id"] != self.owner
                or child["input"]["profile"] != self.parent["input"]["profile"]
                or child["input"].get("idea_id") is not None
                or child["version"] != 1
                or child["input"]["request_id"] != f"{self.parent['run_id']}-candidate-{index}"
                or datetime.fromisoformat(child["created_at"])
                < datetime.fromisoformat(self.parent["created_at"])
            ):
                raise ValueError("Child owner/profile/request identity differs from Discover creation")
        self.created: list[str] = []
        self.active = self.parent["run_id"]
        self.mismatch = False

    @property
    def run(self) -> dict[str, Any]:
        return self.stores[self.parent["run_id"]].run

    def check_update(self, run: dict[str, Any], value: RunUpdate) -> None:
        if value.result:
            if run["input"]["kind"] != "validate" or (
                value.result.idea_id,
                value.result.version,
                value.result.run_id,
            ) != (run["idea_id"], run["version"], run["run_id"]):
                raise ValueError("Verdict does not belong to this Validate child")
        if value.evaluation:
            scored = value.evaluation.input
            if (
                (scored.idea_id, scored.version, scored.run_id)
                != (run["idea_id"], run["version"], run["run_id"])
                or scored.profile.model_dump(mode="json") != run["input"]["profile"]
                or value.result is None
                or scored.scores != value.result.scores
                or scored.evidence != value.result.evidence
                or any(
                    getattr(value.evaluation.idea, field) != run["input"]["idea"][field]
                    for field in ("title", "text", "niche")
                )
            ):
                raise ValueError("Scoring snapshot differs from the child verdict/profile")
        if value.discovery:
            if run["run_id"] != self.parent["run_id"]:
                raise ValueError("Only the Discover parent can publish a candidate list")
            for candidate in value.discovery.candidates:
                child = self.stores.get(candidate.validation_run_id)
                if (
                    candidate.validation_run_id not in self.created
                    or child is None
                    or child.run["status"] not in TERMINAL
                    or child.run["input"]["idea"] != candidate.idea.model_dump(mode="json")
                ):
                    raise ValueError("Candidate must match a created, terminal owned child")

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            return self.dispatch(method, path, body, params)
        except (ValueError, KeyError, TypeError):
            self.mismatch = True
            raise

    def dispatch(
        self, method: str, path: str, body: dict[str, Any] | None, params: dict[str, Any] | None
    ) -> Any:
        if method == "POST" and path == "/runs" and params is None:
            payload = RunCreate.model_validate(body).model_dump(mode="json")
            matching = [child for child in self.children if child["input"] == payload]
            if len(matching) != 1:
                raise ValueError("Unrecorded or changed child creation request")
            child = matching[0]
            identifier = child["run_id"]
            if identifier not in self.stores:
                if self.children[len(self.created)]["run_id"] != identifier:
                    raise ValueError("Child creation order differs from capture")
                self.stores[identifier] = ReplayStore(child)
                self.created.append(identifier)
            return copy.deepcopy(self.stores[identifier].run)
        if params != {"user_id": self.owner}:
            raise ValueError("Discover store owner mismatch")
        parts = path.split("/")
        if len(parts) < 3 or parts[1] != "runs" or parts[2] not in self.stores:
            raise ValueError("Unknown or not-yet-created replay run")
        identifier = parts[2]
        store = self.stores[identifier]
        if method == "GET" and len(parts) == 3:
            return copy.deepcopy(store.run)
        if method == "GET" and parts[3:] == ["events"]:
            return [{**copy.deepcopy(event), "sequence": i + 1} for i, event in enumerate(store.events)]
        if method == "PUT" and len(parts) == 3:
            self.check_update(store.run, RunUpdate.model_validate(body))
        self.active = identifier
        value = store.call(method, path, body, params)
        # M2 stores scoring snapshots separately; they are absent from its public RunSnapshot.
        store.run.pop("evaluation", None)
        if isinstance(value, dict):
            value.pop("evaluation", None)
        return value


class DiscoveryService:
    def __init__(self, records: list[TraceRecord], tool: str, store: DiscoveryStore):
        self.records = [row for row in records if row.tool == tool]
        self.position = 0
        self.store, self.mismatch = store, False

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        if self.position >= len(self.records):
            self.mismatch = True
            raise ValueError("Unrecorded Discover dependency call; live fallback forbidden")
        row = self.records[self.position]
        if row.run_id != self.store.active or not same_json(
            row.input,
            {
                "method": method,
                "path": path,
                "body": body,
                "params": params,
            },
        ):
            self.mismatch = True
            raise ValueError("Mismatched dependency request or active run")
        self.position += 1
        if row.error:
            raise HTTPException(ERRORS[row.error], f"Recorded {row.error}")
        return copy.deepcopy(row.output)


def replay_discover(
    initial: dict[str, Any],
    children: list[dict[str, Any]],
    records: list[TraceRecord],
    expected: dict[str, Any],
    token_budget: int = 80000,
    hard_token_limit: int = 200000,
    actions: list[ReplayAction] | None = None,
) -> dict[str, Any]:
    if (
        type(token_budget) is not int
        or type(hard_token_limit) is not int
        or not 1 <= token_budget <= hard_token_limit <= 2000000
        or len(records) > 100
    ):
        raise ValueError("Invalid recorded budgets or dependency count")
    store = DiscoveryStore(initial, children)
    ids = {store.run["run_id"], *(child["run_id"] for child in store.children)}
    if len({(r.run_id, r.step_id) for r in records}) != len(records) or any(
        r.user_id != store.owner
        or r.run_id not in ids
        or r.kind != "tool_call"
        or r.tool not in TOOLS
        or r.redacted
        or scrub(r.input)[1]
        or scrub(r.output)[1]
        or r.error is not None
        and r.error not in ERRORS
        for r in records
    ):
        raise ValueError("Distinct, owned, complete dependency observations are required")
    services = {tool: DiscoveryService(records, tool, store) for tool in TOOLS}
    validate = ValidateWorkflow(
        store, services["verdict"], services["kb"], services["validators"], token_budget, hard_token_limit
    )
    flow = DiscoverWorkflow(validate, services["ideation"])
    if actions is None:
        flow.execute(copy.deepcopy(store.run))
    else:
        if (
            not 1 <= len(actions) <= 8
            or actions[0].response is not None
            or (actions[0].at < datetime.fromisoformat(store.run["created_at"]))
            or any(b.at < a.at for a, b in zip(actions, actions[1:], strict=False))
        ):
            raise ValueError("Record ordered initial execution and at most seven decisions")
        for index, action in enumerate(actions):
            response = action.response
            if index:
                if store.run["status"] == "WAITING_APPROVAL":
                    response = ApprovalInput.model_validate(response).model_dump(mode="json")
                elif store.run["status"] == "WAITING_CLARIFICATION":
                    response = ClarificationInput.model_validate(response).model_dump(
                        mode="json", exclude_none=True
                    )
                else:
                    raise ValueError("Extra Discover decision after a non-paused state")
            with (
                patch("services.orchestrator.discover.datetime", wraps=datetime) as parent_clock,
                patch("services.orchestrator.real.datetime", wraps=datetime) as child_clock,
            ):
                parent_clock.now.return_value = child_clock.now.return_value = action.at
                flow.execute(copy.deepcopy(store.run), response)
    if store.mismatch or any(s.mismatch for s in store.stores.values()):
        raise ValueError("Mismatched Discover state operation")
    if len(store.created) != len(children):
        raise ValueError("Replay left captured child snapshots unused")
    if any(s.mismatch or s.position != len(s.records) for s in services.values()):
        raise ValueError("Mismatched or unconsumed Discover dependency observations")
    if store.run["status"] not in TERMINAL:
        raise ValueError("Recorded decisions must complete the Discover run")
    fields = ("status", "result", "discovery", "error")
    actual = {
        "parent": {key: store.run.get(key) for key in fields},
        "children": {
            identifier: {key: store.stores[identifier].run.get(key) for key in fields}
            for identifier in store.created
        },
    }
    if (
        set(expected) != {"parent", "children"}
        or set(expected["parent"]) != set(fields)
        or (set(expected["children"]) != set(store.created))
        or any(set(value) != set(fields) for value in expected["children"].values())
    ):
        raise ValueError("Expected parent and every child need explicit terminal outcome fields")
    return {
        "scope": "Actual Discover/Validate supervisors with recorded dependencies and in-memory run graph",
        "matches_expected": same_json(actual, expected),
        "actual": actual,
        "dependency_calls": {name: service.position for name, service in services.items()},
        "actions_replayed": len(actions) if actions is not None else 1,
        "excluded": [
            "Cache",
            "M2 database/transport failure replay",
            "what-if/challenge entry points",
            "model execution",
            "byte-exact event timing and production scheduling",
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
    if (
        bundle["source_commit"] != commit
        or subprocess.check_output(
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
        ).strip()
    ):
        raise ValueError("Replay requires the exact clean captured implementation commit")
    result = replay_discover(
        bundle["initial"],
        bundle["children"],
        [TraceRecord.model_validate(row) for row in bundle["records"]],
        bundle["expected"],
        bundle["token_budget"],
        bundle["hard_token_limit"],
        [ReplayAction.model_validate(a) for a in bundle["actions"]] if "actions" in bundle else None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"source_commit": commit, **result}, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({"matches_expected": result["matches_expected"], "scope": result["scope"]}))
    if not result["matches_expected"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
