"""Two separate diagnostic owners; real local inference, never hosted fallback."""

import argparse
import base64
import json
import secrets
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from scripts.inference_probe import KUBE, NativeValidators, ObservedScorer, isolated_target, sample
from services.orchestrator.real import ValidateWorkflow
from shared.runtime import ServiceClient
from shared.scoring import ROLES


def student(services, barrier, number):
    store = services["store"]
    account = store.call(
        "POST",
        "/auth/register",
        {
            "email": f"concurrent-{secrets.token_hex(12)}@example.invalid",
            "password": secrets.token_urlsafe(32),
        },
    )
    observer = ObservedScorer(services["scorer"])
    result = {"student": number, "session_logged_out": False}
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
                "interests": ["devtools"],
            },
        )
        run = store.call(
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
            store,
            services["verdict"],
            services["kb"],
            NativeValidators(observer),
            token_budget=200000,
            hard_token_limit=200000,
        )
        barrier.wait(timeout=30)
        start = time.perf_counter()
        flow.execute(run)
        result["seconds"] = time.perf_counter() - start
        terminal = store.call("GET", f"/runs/{run['run_id']}", params={"user_id": owner})
        result.update(
            terminal_status=terminal["status"], verdict=(terminal.get("result") or {}).get("verdict")
        )
    finally:
        # Abort peers waiting for setup if this diagnostic owner fails early.
        barrier.abort()
        store.call("POST", "/auth/logout", {"token": account["token"]})
        result["session_logged_out"] = True
    result["scoring_calls"] = observer.rows
    final = {r["role"]: r for r in observer.rows}
    result["capacity_rejections"] = sum(r["status"] == 429 for r in observer.rows)
    result["all_roles_valid"] = set(final) == set(ROLES) and all(
        r["status"] == 200 and not r["error"] for r in final.values()
    )
    return result


def execute_pair(services):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(student, services, barrier, i) for i in (1, 2)]
        rows = []
        for number, future in enumerate(futures, 1):
            try:
                rows.append(future.result(timeout=300))
            except Exception:
                # Never publish credentials, upstream errors, bodies or session IDs.
                rows.append(
                    {
                        "student": number,
                        "diagnostic_error": True,
                        "all_roles_valid": False,
                        "session_logged_out": "unverified",
                    }
                )
        return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or not args.out.resolve().is_relative_to(Path("outputs").resolve()):
        raise ValueError("Choose a new output under ignored outputs")
    if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
        raise ValueError("Commit diagnostic source before execution")
    target = isolated_target(
        json.loads(
            subprocess.check_output(
                KUBE + ["get", "deployment", "scorer-experiment", "-o", "json"], text=True
            )
        )
    )
    ports = {"store": (18121, "M2"), "kb": (18122, "kb"), "verdict": (18123, "M11"), "scorer": (18124, "M10")}
    for port, module in ports.values():
        with httpx.Client(timeout=5, trust_env=False) as client:
            reply = client.get(f"http://127.0.0.1:{port}/health")
            reply.raise_for_status()
            if reply.json().get("module") != module:
                raise ValueError("Unexpected fixed project service")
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
        raise ValueError("Experimental model identity mismatch")
    samples, stop = [], threading.Event()

    def sampling():
        for _ in range(60):
            samples.append(sample())
            if stop.wait(5):
                break

    sampler = threading.Thread(target=sampling, daemon=True)
    sampler.start()
    started = time.perf_counter()
    try:
        rows = execute_pair(services)
    finally:
        stop.set()
        sampler.join(timeout=25)
    result = {
        "scope": "Two distinct synthetic owners, simultaneous native Validate, isolated local inference",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "target": target,
        "model_identity": model,
        "hosted_fallback_enabled": False,
        "seconds": time.perf_counter() - started,
        "students": rows,
        "samples": samples,
        "both_valid": all(r["all_roles_valid"] for r in rows),
        "quality_acceptance": False,
        "limitations": [
            "Two short native runs; not gateway throughput or sustained capacity",
            "No HPA scale-out or model-quality acceptance established",
            "GPU measurements cover the whole device; sampled maxima are not proven peaks",
            "429 and scorer validation failures remain visible; no success-only reruns",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in result.items() if k in ("seconds", "students", "both_valid")}))
    if not result["both_valid"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
