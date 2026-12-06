"""Actual UI-proxy Discover diagnostic; requires a deliberate one-token automatic allowance."""

import argparse
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx


def wait(client: httpx.Client, run_id: str) -> dict[str, Any]:
    for _ in range(900):
        response = client.get(f"/runs/{run_id}")
        response.raise_for_status()
        value: dict[str, Any] = response.json()
        if value["status"] not in ("QUEUED", "RUNNING"):
            return value
        time.sleep(1)
    raise TimeoutError("Discover remained active for fifteen minutes")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18092/api")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=20, trust_env=False) as client:
        client.get("/ready").raise_for_status()
        capability = client.get("/capabilities")
        capability.raise_for_status()
        assert capability.json().get("discover") is True
        client.post(
            "/auth/register",
            json={
                "email": f"discover-{secrets.token_hex(8)}@example.invalid",
                "password": secrets.token_urlsafe(24),
            },
        ).raise_for_status()
        client.put(
            "/profile",
            json={
                "skills": ["python", "typescript"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["developer tools"],
            },
        ).raise_for_status()
        reports = []
        body = {
            "title": "Developer workflow tools",
            "text": "Find scoped student project hypotheses about developer workflow tools.",
            "niche": "general",
        }
        for approved in (False, True):
            headers = {"Idempotency-Key": secrets.token_hex(16)}
            first = client.post("/discover", json=body, headers=headers)
            first.raise_for_status()
            run_id = first.json()["run_id"]
            repeated = client.post("/discover", json=body, headers=headers)
            repeated.raise_for_status()
            assert repeated.json()["run_id"] == run_id
            changed = client.post("/discover", json={**body, "title": "Different topic"}, headers=headers)
            assert changed.status_code == 409
            current = wait(client, run_id)
            assert current["status"] == "WAITING_APPROVAL", (
                "Set the automatic allowance to one for this diagnostic"
            )
            decisions: list[dict[str, Any]] = [{"action": "approve", "approved": approved}]
            client.post(f"/runs/{run_id}/approve", json={"approved": approved}).raise_for_status()
            current = wait(client, run_id)
            for _ in range(9):
                if current["status"] == "WAITING_CLARIFICATION":
                    fields = current["pending"]["fields"]
                    answer = {
                        k: v
                        for k, v in {"target_customer": "Student developers", "estimated_hours": 20}.items()
                        if k in fields
                    }
                    decisions.append({"action": "answer", "fields": fields})
                    client.post(f"/runs/{run_id}/answer", json=answer).raise_for_status()
                elif current["status"] == "WAITING_APPROVAL":
                    decisions.append({"action": "approve", "approved": True})
                    client.post(f"/runs/{run_id}/approve", json={"approved": True}).raise_for_status()
                else:
                    break
                current = wait(client, run_id)
            assert current["status"] == ("SUCCEEDED" if approved else "DECLINED"), current.get("error")
            assert current["result"] is None
            versions = client.get(f"/ideas/{current['idea_id']}/versions")
            versions.raise_for_status()
            assert versions.json()[-1]["run_id"] == run_id
            children = []
            for candidate in (current.get("discovery") or {}).get("candidates", []):
                child = client.get(f"/runs/{candidate['validation_run_id']}")
                child.raise_for_status()
                children.append(
                    {
                        "run_id": child.json()["run_id"],
                        "status": child.json()["status"],
                        "verdict": (child.json().get("result") or {}).get("verdict"),
                    }
                )
            reports.append(
                {
                    "run_id": run_id,
                    "status": current["status"],
                    "same_run_on_retry": True,
                    "changed_input_http": changed.status_code,
                    "history_link": True,
                    "decisions": decisions,
                    "discovery": current.get("discovery"),
                    "children": children,
                }
            )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(
                {
                    "scope": (
                        "Actual local cluster / UI proxy; AI-authored diagnostic inputs, "
                        "not held-out evaluation"
                    ),
                    "model_stage": "Local base model; fine-tuning and semantic quality pending",
                    "runs": reports,
                    "credentials": "Generated only in memory and omitted",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(json.dumps({"statuses": [r["status"] for r in reports], "output": str(args.out)}))


if __name__ == "__main__":
    main()
