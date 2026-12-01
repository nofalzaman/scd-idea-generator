"""Actual public API round trips. Configure a one-token automatic allowance for this diagnostic."""

import argparse
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx


def wait(client: httpx.Client, identifier: str) -> dict[str, Any]:
    for _ in range(240):
        response = client.get(f"/runs/{identifier}")
        response.raise_for_status()
        value: dict[str, Any] = response.json()
        if value["status"] not in ("QUEUED", "RUNNING"):
            return value
        time.sleep(1)
    raise TimeoutError("The real run did not leave its active state within four minutes")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18092/api")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=20, trust_env=False) as client:
        client.get("/ready").raise_for_status()
        capabilities = client.get("/capabilities")
        capabilities.raise_for_status()
        assert capabilities.json()["mode"] == "real"
        client.post(
            "/auth/register",
            json={
                "email": f"phase3-diagnostic-{secrets.token_hex(8)}@example.invalid",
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
                "interests": ["devtools"],
            },
        ).raise_for_status()
        results = []
        for approved in (False, True):
            response = client.post(
                "/validate",
                headers={"Idempotency-Key": secrets.token_hex(16)},
                json={
                    "title": "open source workflow automation n8n Activepieces Zapier",
                    "text": "A workflow helper connecting existing developer tools.",
                },
            )
            response.raise_for_status()
            identifier = response.json()["run_id"]
            paused = wait(client, identifier)
            assert paused["status"] == "WAITING_CLARIFICATION", paused["status"]
            client.post(
                f"/runs/{identifier}/answer",
                json={
                    "target_customer": "Small software teams",
                    "estimated_hours": 100,
                },
            ).raise_for_status()
            paused = wait(client, identifier)
            assert paused["status"] == "WAITING_APPROVAL", paused["status"]
            assert paused["pending"]["budget_tokens"] == 1
            client.post(f"/runs/{identifier}/approve", json={"approved": approved}).raise_for_status()
            final = wait(client, identifier)
            assert final["status"] == ("SUCCEEDED" if approved else "DECLINED"), final["status"]
            if approved:
                assert final["result"] and not final["result"]["synthetic"]
            else:
                assert final["result"] is None
            # Read bounded event output through SSE after the terminal state.
            with client.stream("GET", f"/runs/{identifier}/events") as stream:
                stream.raise_for_status()
                events = [json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: ")]
            spent = [e for e in events if e.get("kind") == "spend"]
            if not approved:
                assert not spent
            results.append(
                {
                    "run_id": identifier,
                    "decision": "approve" if approved else "decline",
                    "status": final["status"],
                    "verdict": final["result"],
                    "event_kinds": [e["kind"] for e in events if "kind" in e],
                    "usage": [e["data"] for e in spent],
                }
            )
    report = {
        "scope": "Deployed API/UI proxy; AI-authored diagnostic ideas, not held-out evaluation",
        "temporary_automatic_token_allowance": 1,
        "mode": "real",
        "results": results,
        "credentials": "Generated only in memory; omitted from output",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "mode": "real",
                "cases": [
                    {
                        "decision": r["decision"],
                        "status": r["status"],
                        "verdict": r["verdict"]["verdict"] if r["verdict"] else None,
                    }
                    for r in results
                ],
            }
        )
    )


if __name__ == "__main__":
    main()
