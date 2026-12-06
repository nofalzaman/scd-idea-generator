"""Bounded loopback-only authenticated reads; never invoke models or export credentials."""

import argparse
import json
import math
import secrets
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def validate(base_url: str, requests: int, concurrency: int) -> None:
    url = urlsplit(base_url)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path.rstrip("/") != "/api"
    ):
        raise ValueError("Use the loopback UI proxy URL ending in /api")
    if not 1 <= requests <= 100 or not 1 <= concurrency <= 5:
        raise ValueError("At most 100 reads and five concurrent clients are allowed")


def snapshot() -> dict:
    result = {"at": datetime.now(UTC).isoformat()}
    for name, args in {
        "pods": ["get", "--raw", "/apis/metrics.k8s.io/v1beta1/namespaces/idea-validator/pods"],
        "hpa": ["get", "hpa", "gateway", "-o", "json"],
    }.items():
        proc = subprocess.run(
            ["kubectl", "--context", "scd-idea-generator", "-n", "idea-validator", *args],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        # Never persist arbitrary CLI error strings or configuration.
        result[name] = json.loads(proc.stdout) if proc.returncode == 0 else {"unavailable": True}
    return result


def measure(client: httpx.Client, requests: int, concurrency: int) -> dict:
    def read(_: int) -> tuple[str, float]:
        started = time.perf_counter()
        try:
            response = client.get("/api/profile")
            status = str(response.status_code)
            if response.status_code == 200 and not isinstance(response.json().get("skills"), list):
                status = "invalid_body"
        except (httpx.HTTPError, ValueError):
            status = "request_error"
        return status, time.perf_counter() - started

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        rows = list(pool.map(read, range(requests)))
    elapsed = time.perf_counter() - started
    times = sorted(duration for _, duration in rows)
    statuses = dict(Counter(status for status, _ in rows))
    return {
        "requests": requests,
        "concurrency": concurrency,
        "elapsed_seconds": elapsed,
        "requests_per_second": requests / elapsed,
        "latency_p50_seconds": times[math.ceil(len(times) * 0.50) - 1],
        "latency_p95_seconds": times[math.ceil(len(times) * 0.95) - 1],
        "latency_max_seconds": times[-1],
        "statuses": statuses,
        "all_reads_valid": statuses == {"200": requests},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18092/api")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    validate(args.base_url, args.requests, args.concurrency)
    if args.out.exists():
        raise ValueError("Preserve previous results; choose a new output file")
    url = urlsplit(args.base_url)
    origin = f"http://{url.netloc}"
    before = snapshot()
    with httpx.Client(base_url=origin, timeout=15, trust_env=False, follow_redirects=False) as client:
        client.get("/api/ready").raise_for_status()
        # Unique throwaway diagnostic account; no credentials or cookies enter the report.
        client.post(
            "/api/auth/register",
            json={
                "email": f"load-{secrets.token_hex(12)}@example.invalid",
                "password": secrets.token_urlsafe(32),
            },
        ).raise_for_status()
        client.put(
            "/api/profile",
            json={
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["developer tools"],
            },
        ).raise_for_status()
        result = measure(client, args.requests, args.concurrency)
        client.post("/api/auth/logout").raise_for_status()
    value = {
        "scope": "Authenticated profile reads via UI proxy; no model, retrieval or provider calls",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "base_url": args.base_url,
        "before": before,
        "measurement": result,
        "after": snapshot(),
        "limitations": [
            "One shared diagnostic session; not distinct simultaneous students",
            "Short read burst cannot establish sustained capacity, inference load or HPA scale-out",
            "Metrics-server samples may overlap; do not interpret idle usage as peak demand",
            "Resource requests remain provisional pending representative workflow load",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["all_reads_valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
