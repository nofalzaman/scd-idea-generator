"""Actual API smoke check. Output is labelled synthetic and excludes credentials/session tokens."""

import argparse
import json
import secrets
import time
from pathlib import Path

import httpx


def wait(client: httpx.Client, run_id: str) -> dict:
    for _ in range(90):
        response = client.get(f"/runs/{run_id}")
        response.raise_for_status()
        value = response.json()
        if value["status"] in ("SUCCEEDED", "FAILED", "TIMED_OUT", "DECLINED"):
            if value["status"] != "SUCCEEDED":
                raise RuntimeError(f"Run failed: {value['status']}")
            return value
        time.sleep(0.5)
    raise TimeoutError("Fixture run did not finish within 45 seconds")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18090")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--origin", help="Exercise the browser's same-origin request policy")
    args = parser.parse_args()
    started = time.perf_counter()
    headers = {"Origin": args.origin} if args.origin else {}
    with httpx.Client(base_url=args.base_url, timeout=15, trust_env=False, headers=headers) as client:
        client.get("/ready").raise_for_status()
        credentials = {
            "email": f"smoke-{secrets.token_hex(8)}@example.invalid",
            "password": secrets.token_urlsafe(24),
        }
        response = client.post("/auth/register", json=credentials)
        response.raise_for_status()
        assert "token" not in response.json()
        profile = {
            "skills": ["python"],
            "hours_per_week": 10,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        }
        response = client.put("/profile", json=profile)
        response.raise_for_status()
        initial_version = response.json()["version"]
        idea = {
            "title": "Phase-one contract smoke",
            "text": "A synthetic request to verify the deployed service contract.",
        }
        response = client.post("/validate", json=idea)
        response.raise_for_status()
        first = wait(client, response.json()["run_id"])
        assert first["result"]["synthetic"] and first["result"]["score"] == 70.5
        assert first["result"]["verdict"] == "GO"
        profile.update(hours_per_week=2, weeks_available=10, team_size=1)
        response = client.put("/profile", json=profile)
        response.raise_for_status()
        updated_version = response.json()["version"]
        response = client.post("/validate", json=idea)
        response.raise_for_status()
        second = wait(client, response.json()["run_id"])
        assert second["result"]["verdict"] == "NO-GO" and "gap 80" in second["result"]["explanation"]
        assert updated_version > initial_version
        evidence = {
            "mode": "fixture",
            "synthetic": True,
            "ready": True,
            "registration": "passed",
            "profile_versions": [initial_version, updated_version],
            "first_run": first["run_id"],
            "first_verdict": first["result"]["verdict"],
            "first_score": first["result"]["score"],
            "changed_run": second["run_id"],
            "changed_verdict": second["result"]["verdict"],
            "hours_gap": 80,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
