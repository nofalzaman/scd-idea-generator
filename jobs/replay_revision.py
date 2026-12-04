"""Replay existing owned revision runs; never create or approve a live revision."""

import argparse
import copy
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pydantic import TypeAdapter

from jobs.replay_validate import ReplayAction, ReplayStore, StrictRecordedService
from services.agentops.records import TraceRecord, scrub
from services.agentops.replay import same_json
from services.orchestrator.challenge import ChallengeWorkflow
from services.orchestrator.real import ValidateWorkflow
from shared.application import TERMINAL, ApprovalInput, ClarificationInput, RunSnapshot, RunUpdate
from shared.revisions import RunIdentifier, ScoredEvaluation


class RevisionStore(ReplayStore):
    def __init__(self, initial: dict[str, Any], base: dict[str, Any], evaluation: dict[str, Any] | None):
        run = RunSnapshot.model_validate(initial).model_dump(mode="json")
        self.base = RunSnapshot.model_validate(base).model_dump(mode="json")
        self.base_evaluation = ScoredEvaluation.model_validate(evaluation) if evaluation is not None else None
        origin = run["input"].get("origin")
        for value in (run, self.base):
            TypeAdapter(RunIdentifier).validate_python(value["run_id"])
            if (
                value["id"] != value["run_id"]
                or value["user_id"] != value["input"]["user_id"]
                or scrub(value)[1]
            ):
                raise ValueError("Owned credential-free run snapshots with matching IDs are required")
        if (
            not origin
            or run["status"] != "QUEUED"
            or run["pending"]
            or any(run[k] is not None for k in ("result", "discovery", "error"))
            or run["input"]["kind"] != "validate"
            or self.base["input"]["kind"] != "validate"
            or self.base["status"] != "SUCCEEDED"
            or self.base["result"] is None
            or run["user_id"] != self.base["user_id"]
            or run["idea_id"] != self.base["idea_id"]
            or run["input"]["idea_id"] != run["idea_id"]
            or origin["base_run_id"] != self.base["run_id"]
            or run["run_id"] == self.base["run_id"]
            or run["version"] <= self.base["version"]
            or datetime.fromisoformat(run["created_at"]) < datetime.fromisoformat(self.base["created_at"])
        ):
            raise ValueError("A fresh revision of a completed owned Validate run is required")
        result = self.base["result"]
        if (result["run_id"], result["idea_id"], result["version"]) != (
            self.base["run_id"],
            self.base["idea_id"],
            self.base["version"],
        ):
            raise ValueError("Base verdict identity differs from its run")
        if self.base_evaluation is not None:
            self.validate_evaluation(self.base, self.base_evaluation, result)
            if scrub(self.base_evaluation.model_dump(mode="json"))[1]:
                raise ValueError("Base evaluation contains structured credentials")
        if origin["action"] == "challenge":
            if (
                self.base_evaluation is None
                or not same_json(run["input"]["profile"], self.base["input"]["profile"])
                or not same_json(run["input"]["idea"], self.base_evaluation.idea.model_dump(mode="json"))
            ):
                raise ValueError("Challenge must preserve the base idea/profile and scoring snapshot")
            if not set(origin["challenge"]["evidence_ids"]) <= {
                e.evidence_id for e in self.base_evaluation.input.evidence
            }:
                raise ValueError("Challenge references unknown base evidence")
        self.evaluation_reads = 0
        self.evaluation: dict[str, Any] | None = None
        super().__init__(run)

    @staticmethod
    def validate_evaluation(run: dict[str, Any], snapshot: ScoredEvaluation, result: dict[str, Any]) -> None:
        scored = snapshot.input
        if (
            (scored.run_id, scored.idea_id, scored.version) != (run["run_id"], run["idea_id"], run["version"])
            or not same_json(scored.profile.model_dump(mode="json"), run["input"]["profile"])
            or not same_json([s.model_dump(mode="json") for s in scored.scores], result["scores"])
            or not same_json([e.model_dump(mode="json") for e in scored.evidence], result["evidence"])
            or any(getattr(snapshot.idea, k) != run["input"]["idea"][k] for k in ("title", "text", "niche"))
        ):
            raise ValueError("Scoring snapshot differs from its owned verdict/idea/profile")

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            if method == "GET" and path == f"/runs/{self.base['run_id']}/evaluation":
                if params != {"user_id": self.run["user_id"]} or self.base_evaluation is None:
                    raise ValueError("Unowned or unavailable base evaluation")
                self.evaluation_reads += 1
                return self.base_evaluation.model_dump(mode="json")
            if method == "PUT":
                update = RunUpdate.model_validate(body)
                if update.result:
                    if (update.result.run_id, update.result.idea_id, update.result.version) != (
                        self.run["run_id"],
                        self.run["idea_id"],
                        self.run["version"],
                    ):
                        raise ValueError("Revision verdict identity mismatch")
                if update.evaluation:
                    assert update.result is not None
                    self.validate_evaluation(
                        self.run, update.evaluation, update.result.model_dump(mode="json")
                    )
            value = super().call(method, path, body, params)
            captured = self.run.pop("evaluation", None)
            if captured is not None:
                self.evaluation = captured
            if isinstance(value, dict):
                value.pop("evaluation", None)
            return value
        except (ValueError, KeyError, TypeError):
            self.mismatch = True
            raise


def replay_revision(
    initial: dict[str, Any],
    base: dict[str, Any],
    base_evaluation: dict[str, Any] | None,
    records: list[TraceRecord],
    expected: dict[str, Any],
    token_budget: int = 80000,
    hard_token_limit: int = 200000,
    actions: list[ReplayAction] | None = None,
) -> dict[str, Any]:
    store = RevisionStore(initial, base, base_evaluation)
    if (
        type(token_budget) is not int
        or type(hard_token_limit) is not int
        or not 1 <= token_budget <= hard_token_limit <= 2000000
        or len(records) > 100
    ):
        raise ValueError("Invalid budgets or record count")
    tools = ("kb", "validators", "verdict", "critic")
    if len({r.step_id for r in records}) != len(records) or any(
        (r.user_id, r.run_id) != (store.run["user_id"], store.run["run_id"])
        or r.kind != "tool_call"
        or r.tool not in tools
        or r.redacted
        or scrub(r.input)[1]
        or scrub(r.output)[1]
        or r.error not in (None, "timeout", "unavailable", "rejected", "exception")
        for r in records
    ):
        raise ValueError("Complete owned dependency-only observations are required")
    services = {name: StrictRecordedService(records, name) for name in tools}
    validate = ValidateWorkflow(
        store, services["verdict"], services["kb"], services["validators"], token_budget, hard_token_limit
    )
    action = store.run["input"]["origin"]["action"]
    flow = ChallengeWorkflow(validate, services["critic"]) if action == "challenge" else validate
    if actions is None:
        flow.execute(copy.deepcopy(store.run))
    else:
        if (
            not 1 <= len(actions) <= 8
            or actions[0].response is not None
            or actions[0].at < datetime.fromisoformat(store.run["created_at"])
            or any(b.at < a.at for a, b in zip(actions, actions[1:], strict=False))
        ):
            raise ValueError("Record ordered initial execution and at most seven decisions")
        for index, item in enumerate(actions):
            response = item.response
            if index:
                if store.run["status"] == "WAITING_APPROVAL":
                    response = ApprovalInput.model_validate(response).model_dump(mode="json")
                elif store.run["status"] == "WAITING_CLARIFICATION" and action == "whatif":
                    response = ClarificationInput.model_validate(response).model_dump(
                        mode="json", exclude_none=True
                    )
                else:
                    raise ValueError("Extra decision after a non-paused revision")
            with (
                patch("services.orchestrator.real.datetime", wraps=datetime) as v,
                patch("services.orchestrator.challenge.datetime", wraps=datetime) as c,
            ):
                v.now.return_value = c.now.return_value = item.at
                flow.execute(copy.deepcopy(store.run), response)
    for service in services.values():
        if service.mismatch:
            raise ValueError("Mismatched revision dependency call")
        service.assert_consumed()
    if store.mismatch or store.run["status"] not in TERMINAL:
        raise ValueError("Revision must complete without mismatched store operations")
    actual = {k: store.run.get(k) for k in ("status", "result", "error")}
    actual["evaluation"] = store.evaluation
    if set(expected) != set(actual):
        raise ValueError("Expected outcome needs status, result, error and evaluation")
    return {
        "scope": "Actual revision supervisor with recorded dependencies; no live model/database",
        "matches_expected": same_json(actual, expected),
        "actual": actual,
        "action": action,
        "dependency_calls": {name: len(s.records) for name, s in services.items()},
        "base_evaluation_reads": store.evaluation_reads,
        "actions_replayed": len(actions) if actions else 1,
        "excluded": [
            "M2 creation/idempotency/database failures",
            "cache/Redis expiry",
            "model and verdict semantics",
            "production scheduling",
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
    result = replay_revision(
        bundle["initial"],
        bundle["base"],
        bundle["base_evaluation"],
        [TraceRecord.model_validate(r) for r in bundle["records"]],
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
