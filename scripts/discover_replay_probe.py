"""Bounded native Discover decline capture; proposal and scoring clients are forbidden."""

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

from jobs.replay_discover import replay_discover
from jobs.replay_validate import ReplayAction
from services.agentops.records import TraceRecord
from services.orchestrator.discover import DiscoverWorkflow
from services.orchestrator.real import ValidateWorkflow
from shared.runtime import ServiceClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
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
    for port, module in ((18321, "M2"), (18322, "kb")):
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
    store = ServiceClient("http://127.0.0.1:18321", token, timeout=30)
    kb = ServiceClient("http://127.0.0.1:18322", token, timeout=30)
    records = []

    class Blocked:
        calls = 0

        def call(self, *args, **kwargs):
            self.calls += 1
            raise RuntimeError("Ideation/scoring/verdict calls forbidden in this diagnostic")

    blocked = Blocked()
    account = store.call(
        "POST",
        "/auth/register",
        {
            "email": f"discover-replay-{secrets.token_hex(10)}@example.invalid",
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
        initial = store.call(
            "POST",
            "/runs",
            {
                "user_id": owner,
                "profile": profile,
                "kind": "discover",
                "request_id": "discover-decline-" + secrets.token_hex(12),
                "idea": {
                    "title": "open source workflow automation n8n Activepieces Zapier",
                    "text": "An explicitly synthetic Discover allowance-decline diagnostic.",
                },
            },
        )

        class RecordedKB:
            def call(self, method, path, body=None, params=None):
                value = kb.call(method, path, body, params)
                records.append(
                    TraceRecord(
                        user_id=owner,
                        run_id=initial["run_id"],
                        step_id=len(records) + 1,
                        agent="fresh-private-native-recorder",
                        kind="tool_call",
                        tool="kb",
                        input={"method": method, "path": path, "body": body, "params": params},
                        output=copy.deepcopy(value),
                    )
                )
                return value

        validate = ValidateWorkflow(store, blocked, RecordedKB(), blocked, token_budget=1)
        flow = DiscoverWorkflow(validate, blocked)
        actions = [ReplayAction(at=datetime.now(UTC))]
        flow.execute(copy.deepcopy(initial))
        paused = store.call("GET", f"/runs/{initial['run_id']}", params={"user_id": owner})
        if paused["status"] != "WAITING_APPROVAL" or blocked.calls:
            raise RuntimeError("Diagnostic did not stop before proposal/model execution")
        actions.append(ReplayAction(at=datetime.now(UTC), response={"approved": False}))
        flow.execute(paused, {"approved": False})
        terminal = store.call("GET", f"/runs/{initial['run_id']}", params={"user_id": owner})
        if terminal["status"] != "DECLINED" or blocked.calls:
            raise RuntimeError("Discover decline did not remain generation-free")
        expected = {
            "parent": {k: terminal.get(k) for k in ("status", "result", "discovery", "error")},
            "children": {},
        }
        bundle = {
            "source_commit": source,
            "initial": initial,
            "children": [],
            "records": [r.model_dump(mode="json") for r in records],
            "expected": expected,
            "token_budget": 1,
            "hard_token_limit": 200000,
            "actions": [a.model_dump(mode="json") for a in actions],
        }
        path = root / "bundle.json"
        path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8", newline="\n")

        def forbidden(*args, **kwargs):
            raise RuntimeError("Offline Discover replay attempted a live client")

        with (
            patch("httpx.Client", forbidden),
            patch("socket.create_connection", forbidden),
            patch("redis.Redis.from_url", forbidden),
        ):
            replayed = replay_discover(initial, [], records, expected, token_budget=1, actions=actions)
        if not replayed["matches_expected"]:
            raise RuntimeError("Native Discover recording did not reproduce its terminal outcome")
    finally:
        store.call("POST", "/auth/logout", {"token": account["token"]})
    proof = {
        "source_commit": source,
        "status": terminal["status"],
        "matches_expected": True,
        "actions_replayed": 2,
        "children_created": 0,
        "forbidden_dependency_calls": blocked.calls,
        "dependency_calls": replayed["dependency_calls"],
        "hosted_calls": 0,
        "live_clients_blocked_during_replay": True,
        "session_logged_out": True,
        "bundle_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "scope": (
            "Native Discover parent with real cluster store/KB and diagnostic allowance decline; "
            "ideation/scoring/verdict clients blocked, no positive Discover or child-model acceptance"
        ),
    }
    (root / "summary.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(proof))


if __name__ == "__main__":
    main()
