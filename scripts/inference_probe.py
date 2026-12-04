"""One local-only native Validate diagnostic against real laptop-cluster dependencies."""

import argparse
import base64
import json
import secrets
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import HTTPException

from services.orchestrator.real import ValidateWorkflow
from services.validators.api import Validators
from shared.runtime import Service, ServiceClient
from shared.scoring import ROLES, ScoreRequest

KUBE = ["kubectl", "--context", "scd-idea-generator", "-n", "idea-validator"]


def isolated_target(deployment: dict[str, Any]) -> dict[str, str]:
    if deployment["metadata"]["name"] != "scorer-experiment":
        raise ValueError("Only the isolated scorer experiment is allowed")
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    env = {entry["name"]: entry.get("value") for entry in container["env"]}
    if env.get("GEMINI_FALLBACK_ENABLED") != "false":
        raise ValueError("Hosted fallback must be explicitly disabled")
    if env.get("SCORING_MODEL") != "scd-qwen-tuned:experiment-v1":
        raise ValueError("The diagnostic must use the isolated experimental model")
    return {"image": container["image"], "model": env["SCORING_MODEL"]}


def sample() -> dict[str, Any]:
    result: dict[str, Any] = {"at": datetime.now(UTC).isoformat()}
    commands = {
        "pod_metrics": KUBE + ["get", "--raw", "/apis/metrics.k8s.io/v1beta1/namespaces/idea-validator/pods"],
        "gpu": ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
    }
    for key, command in commands.items():
        try:
            value = subprocess.run(command, capture_output=True, text=True, timeout=10, check=False)
            result[key] = (
                (json.loads(value.stdout) if key == "pod_metrics" else value.stdout.strip())
                if value.returncode == 0
                else {"unavailable": True}
            )
        except (OSError, subprocess.TimeoutExpired, ValueError):
            result[key] = {"unavailable": True}
    return result


class ObservedScorer:
    def __init__(self, target: Service):
        self.target = target
        self.rows: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def call(self, method, path, body=None, params=None):
        started = time.perf_counter()
        record = {"role": body["role"], "status": None, "attempts": None, "error": None}
        try:
            reply = self.target.call(method, path, body, params)
            record.update(
                status=200,
                attempts=reply.get("attempts"),
                error=bool(reply.get("error")),
                fallback=reply.get("fallback"),
            )
            return reply
        except HTTPException as error:
            record["status"] = error.status_code
            record["error"] = True
            raise
        finally:
            record["seconds"] = time.perf_counter() - started
            with self.lock:
                self.rows.append(record)


class NativeValidators:
    def __init__(self, scorer: ObservedScorer):
        self.validators = Validators(scorer)

    def call(self, method, path, body=None, params=None):
        if method != "POST" or path != "/validate":
            raise ValueError("Unexpected diagnostic validator operation")
        return self.validators.execute(ScoreRequest.model_validate(body))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or not args.out.resolve().is_relative_to(Path("outputs").resolve()):
        raise ValueError("Choose a new diagnostic output under ignored outputs")
    if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
        raise ValueError("Commit the diagnostic source before recording its identity")
    deployment = json.loads(
        subprocess.check_output(KUBE + ["get", "deployment", "scorer-experiment", "-o", "json"], text=True)
    )
    target = isolated_target(deployment)
    ports = {"store": (18121, "M2"), "kb": (18122, "kb"), "verdict": (18123, "M11"), "scorer": (18124, "M10")}
    # These must be project-only loopback tunnels, never arbitrary browser-supplied endpoints.
    for port, module in ports.values():
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.get(f"http://127.0.0.1:{port}/health")
            response.raise_for_status()
            if response.json().get("module") != module:
                raise ValueError("Unexpected loopback service")
    encoded = subprocess.check_output(
        KUBE + ["get", "secret", "idea-secrets", "-o", "jsonpath={.data.SERVICE_TOKEN}"], text=True
    )
    token = base64.b64decode(encoded).decode()
    services = {
        name: ServiceClient(f"http://127.0.0.1:{port}", token, timeout=200)
        for name, (port, _) in ports.items()
    }
    model = services["scorer"].call("GET", "/metadata")
    if model["model"] != target["model"]:
        raise ValueError("Scorer model identity does not match its deployment")
    account = services["store"].call(
        "POST",
        "/auth/register",
        {
            "email": f"inference-probe-{secrets.token_hex(10)}@example.invalid",
            "password": secrets.token_urlsafe(32),
        },
    )
    samples: list[dict[str, Any]] = []
    stop = threading.Event()

    def sampling():
        for _ in range(60):
            samples.append(sample())
            if stop.wait(5):
                break

    worker = threading.Thread(target=sampling, daemon=True)
    scorer = ObservedScorer(services["scorer"])
    try:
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
                "interests": ["devtools"],
            },
        )
        run = services["store"].call(
            "POST",
            "/runs",
            {
                "user_id": owner,
                "profile": profile,
                "idea": {
                    "title": "open source workflow automation n8n Activepieces Zapier",
                    "text": "A workflow helper connecting existing developer tools.",
                    "target_customer": "Student developers",
                    "estimated_hours": 20,
                    "niche": "general",
                },
            },
        )
        flow = ValidateWorkflow(
            services["store"],
            services["verdict"],
            services["kb"],
            NativeValidators(scorer),
            token_budget=200000,
            hard_token_limit=200000,
        )
        worker.start()
        started = time.perf_counter()
        flow.execute(run)
        elapsed = time.perf_counter() - started
        terminal = services["store"].call("GET", f"/runs/{run['run_id']}", params={"user_id": owner})
        events = services["store"].call("GET", f"/runs/{run['run_id']}/events", params={"user_id": owner})
        spend = [
            {
                key: row["data"].get(key)
                for key in (
                    "cost_usd",
                    "cost_measured",
                    "tokens_in",
                    "tokens_out",
                    "hosted_fallback_used",
                )
            }
            for row in events
            if row["kind"] == "spend"
        ]
    finally:
        stop.set()
        if worker.ident is not None:
            worker.join(timeout=25)
        services["store"].call("POST", "/auth/logout", {"token": account["token"]})
    complete = {r["role"] for r in scorer.rows} == set(ROLES) and len(scorer.rows) == 4
    all_valid = complete and all(r["status"] == 200 and not r["error"] for r in scorer.rows)
    result = {
        "scope": "One native Validate supervisor with real cluster dependencies and isolated local inference",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "target": target,
        "model_identity": model,
        "hosted_fallback_enabled": False,
        "elapsed_seconds": elapsed,
        "terminal_status": terminal["status"],
        "verdict": (terminal.get("result") or {}).get("verdict"),
        "scoring_calls": scorer.rows,
        "all_four_roles_exercised": complete,
        "all_roles_valid": all_valid,
        "spend_observations": spend,
        "samples": samples,
        "quality_acceptance": False,
        "limitations": [
            "One AI-authored diagnostic, not held-out accuracy or sustained capacity",
            "Supervisor and validator execution are native, not gateway-load measurement",
            "GPU samples are whole-device observations, not process-isolated attribution",
            "Metrics-server samples may overlap; cost and unsampled peaks are unmeasured",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: result[k]
                for k in [
                    "elapsed_seconds",
                    "terminal_status",
                    "verdict",
                    "all_four_roles_exercised",
                    "all_roles_valid",
                ]
            }
        )
    )
    if not all_valid or terminal["status"] != "SUCCEEDED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
