"""Fixed local-cluster revision probe; generation is forbidden."""

import argparse
import base64
import copy
import hashlib
import json
import secrets
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from jobs.replay_revision import replay_revision
from jobs.replay_validate import ReplayAction
from services.agentops.records import TraceRecord
from services.orchestrator.challenge import ChallengeWorkflow
from services.orchestrator.real import ValidateWorkflow
from shared.runtime import ServiceClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--action", choices=("challenge", "whatif"), default="challenge")
    args = parser.parse_args()
    repo, root = Path(__file__).resolve().parents[1], args.out.resolve()
    if Path.cwd().resolve() != repo or not root.is_relative_to((repo / "outputs").resolve()):
        raise ValueError("Run from the project root and choose a new ignored outputs directory")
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
            "scripts",
            "config",
            "rubrics",
        ],
        text=True,
    ).strip():
        raise ValueError("Probe implementation must match the committed source")
    root.mkdir(parents=True, exist_ok=False)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    ports = {"store": (18421, "M2"), "kb": (18422, "kb"), "verdict": (18423, "M11")}
    for port, module in ports.values():
        with httpx.Client(trust_env=False, timeout=10) as client:
            response = client.get(f"http://127.0.0.1:{port}/health")
            response.raise_for_status()
            if response.json().get("module") != module:
                raise ValueError("Unexpected project-only loopback service")
    encoded = subprocess.check_output(
        [
            "kubectl",
            "--context",
            "scd-idea-generator",
            "-n",
            "idea-validator",
            "get",
            "secret",
            "idea-secrets",
            "-o",
            "jsonpath={.data.SERVICE_TOKEN}",
        ],
        text=True,
    )
    token = base64.b64decode(encoded).decode()
    clients = {
        name: ServiceClient(f"http://127.0.0.1:{port}", token, timeout=30)
        for name, (port, _) in ports.items()
    }
    store = clients["store"]

    class Blocked:
        calls = 0

        def call(self, *args, **kwargs):
            self.calls += 1
            raise RuntimeError("Generation forbidden in revision diagnostic")

    class Recorder:
        def __init__(self, backend, tool, run, rows):
            self.backend, self.tool, self.run, self.rows = backend, tool, run, rows

        def call(self, method, path, body=None, params=None):
            value = self.backend.call(method, path, body, params)
            self.rows.append(
                TraceRecord(
                    user_id=self.run["user_id"],
                    run_id=self.run["run_id"],
                    step_id=len(self.rows) + 1,
                    agent="private-native-recorder",
                    kind="tool_call",
                    tool=self.tool,
                    input={"method": method, "path": path, "body": body, "params": params},
                    output=copy.deepcopy(value),
                )
            )
            return value

    blocked = Blocked()
    account = store.call(
        "POST",
        "/auth/register",
        {
            "email": f"revision-replay-{secrets.token_hex(10)}@example.invalid",
            "password": secrets.token_urlsafe(32),
        },
    )
    try:
        owner = account["user"]["id"]
        profile = store.call(
            "PUT",
            f"/profiles/{owner}",
            {
                "skills": ["python", "typescript"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["developer tools"],
            },
        )
        base_initial = store.call(
            "POST",
            "/runs",
            {
                "user_id": owner,
                "profile": profile,
                "idea": {
                    "title": "open source workflow automation n8n Activepieces Zapier",
                    "text": "An explicitly synthetic over-capacity diagnostic using public workflow tools.",
                    "target_customer": "Diagnostic student developers",
                    "estimated_hours": 1000,
                },
                "request_id": f"revision-base-{secrets.token_hex(8)}",
            },
        )
        base_rows = []
        ValidateWorkflow(
            store,
            Recorder(clients["verdict"], "verdict", base_initial, base_rows),
            Recorder(clients["kb"], "kb", base_initial, base_rows),
            blocked,
        ).execute(base_initial)
        params = {"user_id": owner}
        base = store.call("GET", f"/runs/{base_initial['run_id']}", params=params)
        if base["status"] != "SUCCEEDED" or base["result"]["verdict"] != "NO-GO":
            raise RuntimeError("Diagnostic base must complete through the actual capacity gate")
        evaluation = store.call("GET", f"/runs/{base['run_id']}/evaluation", params=params)
        if any(s["score"] is not None for s in evaluation["input"]["scores"]):
            raise RuntimeError("Diagnostic base must have no invented numeric scores")
        challenge = {
            "dimension": "demand_pain",
            "objection": "These tool descriptions do not establish repeated customer pain.",
            "evidence_ids": [evaluation["input"]["evidence"][0]["evidence_id"]],
        }
        revision = store.call(
            "POST",
            "/runs",
            {
                **base["input"],
                "idea": evaluation["idea"]
                if args.action == "challenge"
                else {**evaluation["idea"], "estimated_hours": 900},
                "idea_id": base["idea_id"],
                "request_id": f"revision-{args.action}-{secrets.token_hex(8)}",
                "origin": {
                    "action": args.action,
                    "base_run_id": base["run_id"],
                    **({"challenge": challenge} if args.action == "challenge" else {}),
                },
            },
        )
        initial = copy.deepcopy(revision)
        records = []
        flow = ValidateWorkflow(
            store,
            Recorder(clients["verdict"], "verdict", revision, records),
            Recorder(clients["kb"], "kb", revision, records),
            blocked,
        )
        at = datetime.now(UTC)
        worker = ChallengeWorkflow(flow, blocked) if args.action == "challenge" else flow
        worker.execute(revision)
        terminal = store.call("GET", f"/runs/{revision['run_id']}", params=params)
        revised = store.call("GET", f"/runs/{revision['run_id']}/evaluation", params=params)
        if (
            terminal["status"] != "SUCCEEDED"
            or (args.action == "challenge" and revised["challenge"]["status"] != "unverified")
            or blocked.calls
        ):
            raise RuntimeError("Expected a completed no-generation revision")
        if args.action == "challenge" and revised["input"]["scores"] != evaluation["input"]["scores"]:
            raise RuntimeError("Unverified challenge changed saved scores")
        if args.action == "whatif" and (
            revised["idea"]["estimated_hours"] != 900
            or terminal["result"]["verdict"] != "NO-GO"
            or revised["challenge"] is not None
        ):
            raise RuntimeError("What-if must apply the changed estimate without inventing a positive verdict")
        if store.call("GET", f"/runs/{base['run_id']}", params=params) != base:
            raise RuntimeError("Original run changed during revision")
        expected = {k: terminal.get(k) for k in ("status", "result", "error")}
        expected["evaluation"] = revised
        actions = [ReplayAction(at=at)]
        bundle = {
            "source_commit": source,
            "initial": initial,
            "base": base,
            "base_evaluation": evaluation,
            "records": [r.model_dump(mode="json") for r in records],
            "expected": expected,
            "token_budget": 80000,
            "hard_token_limit": 200000,
            "actions": [a.model_dump(mode="json") for a in actions],
        }
        bundle_path = root / "bundle.json"
        bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8", newline="\n")

        def forbidden(*args, **kwargs):
            raise AssertionError("Offline revision replay attempted a live client")

        with (
            patch("httpx.Client", forbidden),
            patch("socket.create_connection", forbidden),
            patch("redis.Redis.from_url", forbidden),
        ):
            result = replay_revision(initial, base, evaluation, records, expected, actions=actions)
        if not result["matches_expected"]:
            raise RuntimeError("Actual recorded revision did not replay")
        summary = {
            "source_commit": source,
            "scope": (
                "Native real-cluster store/KB/verdict with synthetic over-capacity idea; "
                "bounded revision, not accepted-objection/model-quality evidence"
            ),
            "base_status": base["status"],
            "base_verdict": base["result"]["verdict"],
            "revision_status": terminal["status"],
            "revision_version": terminal["version"],
            "action": args.action,
            "challenge_status": revised["challenge"]["status"] if revised["challenge"] else None,
            "base_estimated_hours": evaluation["idea"]["estimated_hours"],
            "revision_estimated_hours": revised["idea"]["estimated_hours"],
            "revision_verdict": terminal["result"]["verdict"],
            "base_unchanged": True,
            "scores_unchanged": revised["input"]["scores"] == evaluation["input"]["scores"],
            "matches_expected": True,
            "dependency_calls": result["dependency_calls"],
            "base_dependency_calls": {
                name: sum(r.tool == name for r in base_rows) for name in ("kb", "verdict")
            },
            "model_generation_calls": blocked.calls,
            "hosted_calls": 0,
            "live_clients_blocked_during_replay": True,
            "bundle_sha256": hashlib.sha256(bundle_path.read_bytes()).hexdigest(),
        }
    finally:
        store.call("POST", "/auth/logout", {"token": account["token"]})
    summary["session_logged_out"] = True
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
