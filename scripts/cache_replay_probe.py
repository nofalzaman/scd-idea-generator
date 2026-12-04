"""Bounded native cache replay probe against the fixed local project cluster."""

import argparse
import base64
import copy
import hashlib
import json
import secrets
import subprocess
from pathlib import Path
from unittest.mock import patch

import httpx

from jobs.replay_validate import replay
from services.agentops.cache_replay import CacheOperation, CacheRecording
from services.agentops.records import TraceRecord
from services.orchestrator.cache import identity as real_identity
from services.orchestrator.real import ValidateWorkflow
from shared.runtime import ServiceClient


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    root = args.out.resolve()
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
    ports = {
        "store": (18221, "M2"),
        "kb": (18222, "kb"),
        "verdict": (18223, "M11"),
        "validators": (18224, "M9"),
    }
    for port, module in ports.values():
        with httpx.Client(trust_env=False, timeout=10) as c:
            r = c.get(f"http://127.0.0.1:{port}/health")
            r.raise_for_status()
            if not r.json()["module"] == module:
                raise RuntimeError("Cache diagnostic invariant failed")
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
    services = {
        n: ServiceClient(f"http://127.0.0.1:{port}", token, timeout=30) for n, (port, _) in ports.items()
    }

    class NoGeneration:
        def __init__(self, backend):
            self.backend = backend
            self.generation_attempts = 0

        def call(self, method, path, body=None, params=None):
            if method != "GET" or path != "/metadata":
                self.generation_attempts += 1
                raise AssertionError("Model generation forbidden in cache diagnostic")
            return self.backend.call(method, path, body, params)

    class Memory:
        def __init__(self):
            self.values = {}

        def get(self, key):
            return copy.deepcopy(self.values.get(key))

        def put(self, key, value, ttl):
            self.values[key] = copy.deepcopy(value)

    class Capture:
        def __init__(self, memory, run):
            self.memory = memory
            self.identities = []
            self.operations = []
            self.run = run

        def identity(self, *args):
            value = real_identity(*args)
            self.identities.append(copy.deepcopy(value))
            return value

        def get(self, key):
            value = self.memory.get(key)
            self.operations.append(CacheOperation(method="get", key=key, value=copy.deepcopy(value)))
            return value

        def put(self, key, value, ttl):
            self.memory.put(key, value, ttl)
            self.operations.append(CacheOperation(method="put", key=key, value=copy.deepcopy(value), ttl=ttl))

        def recording(self):
            return CacheRecording(
                user_id=self.run["user_id"],
                run_id=self.run["run_id"],
                identities=self.identities,
                operations=self.operations,
            )

    class Sink:
        def __init__(self):
            self.rows = []

        def call(self, method, path, body=None, params=None):
            self.rows.append(TraceRecord.model_validate(body))
            return body

    validators = NoGeneration(services["validators"])
    memory = Memory()
    account = None
    summary = []
    try:
        account = services["store"].call(
            "POST",
            "/auth/register",
            {
                "email": f"cache-replay-{secrets.token_hex(10)}@example.invalid",
                "password": secrets.token_urlsafe(32),
            },
        )
        owner = account["user"]["id"]
        profile = services["store"].call(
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
        idea = {
            "title": "open source workflow automation n8n Activepieces Zapier",
            "text": "An explicitly synthetic cache diagnostic comparing public workflow tools.",
            "target_customer": "Diagnostic student developers",
            "estimated_hours": 1000,
        }
        for label in ("cold", "warm"):
            run = services["store"].call(
                "POST",
                "/runs",
                {
                    "user_id": owner,
                    "profile": profile,
                    "idea": idea,
                    "request_id": f"cache-diagnostic-{label}-{secrets.token_hex(8)}",
                },
            )
            capture = Capture(memory, run)
            sink = Sink()
            flow = ValidateWorkflow(
                services["store"],
                services["verdict"],
                services["kb"],
                validators,
                cache=capture,
                trace_sink=sink,
            )
            initial = copy.deepcopy(run)
            with patch("services.orchestrator.real.identity", capture.identity):
                flow.execute(run)
            terminal = services["store"].call("GET", f"/runs/{run['run_id']}", params={"user_id": owner})
            if not terminal["status"] == "SUCCEEDED":
                raise RuntimeError("Cache diagnostic invariant failed")
            expected = {k: terminal.get(k) for k in ("status", "result", "error")}
            recording = capture.recording()
            if not recording.identities[0] is not None:
                raise RuntimeError("Cache diagnostic invariant failed")
            bundle = {
                "source_commit": source,
                "initial": initial,
                "records": [r.model_dump(mode="json") for r in sink.rows],
                "expected": expected,
                "token_budget": 80000,
                "hard_token_limit": 200000,
                "cache_recording": recording.model_dump(mode="json"),
            }
            bundle_path = root / f"{label}-bundle.json"
            bundle_path.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8", newline="\n")

            def forbidden(*args, **kwargs):
                raise AssertionError("Offline replay attempted a live client")

            with (
                patch("httpx.Client", forbidden),
                patch("socket.create_connection", forbidden),
                patch("redis.Redis.from_url", forbidden),
            ):
                result = replay(
                    initial,
                    sink.rows,
                    expected,
                    cache_recording=CacheRecording.model_validate(bundle["cache_recording"]),
                )
            if not result["matches_expected"]:
                raise RuntimeError("Cache diagnostic invariant failed")
            summary.append(
                {
                    "mode": label,
                    "status": terminal["status"],
                    "verdict": terminal["result"]["verdict"],
                    "matches_expected": True,
                    "cache_operations": len(recording.operations),
                    "cache_identities": len(recording.identities),
                    "hits": sum(op.method == "get" and op.value is not None for op in recording.operations),
                    "dependency_calls": result["dependency_calls"],
                    "bundle_sha256": hashlib.sha256(bundle_path.read_bytes()).hexdigest(),
                    "live_clients_blocked_during_replay": True,
                }
            )
        if not (
            summary[1]["hits"] == 2
            and summary[1]["dependency_calls"] == {"kb": 0, "validators": 0, "verdict": 0}
        ):
            raise RuntimeError("Cache diagnostic invariant failed")
        if not validators.generation_attempts == 0:
            raise RuntimeError("Cache diagnostic invariant failed")
    finally:
        if account:
            services["store"].call("POST", "/auth/logout", {"token": account["token"]})
    proof = {
        "source_commit": source,
        "scope": (
            "Native Validate supervisor with real project-cluster store/KB/verdict "
            "and recorded process-memory cache; not live Redis, gateway throughput, "
            "model quality or final release"
        ),
        "model_generation_calls": validators.generation_attempts,
        "hosted_calls": 0,
        "session_logged_out": True,
        "runs": summary,
    }
    (root / "summary.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(proof))


if __name__ == "__main__":
    main()
