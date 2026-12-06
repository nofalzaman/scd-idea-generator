"""Actual owner-scoped version/cache diagnostic; all inputs are AI-authored test data."""

import argparse
import json
import secrets
import time
from pathlib import Path
from typing import Any

import httpx


def settled(client: httpx.Client, run_id: str) -> dict[str, Any]:
    for _ in range(900):
        response = client.get(f"/runs/{run_id}")
        response.raise_for_status()
        run: dict[str, Any] = response.json()
        if run["status"] in ("WAITING_APPROVAL", "WAITING_CLARIFICATION"):
            pending = run["pending"]
            body = (
                {"approved": True}
                if run["status"] == "WAITING_APPROVAL"
                else {
                    k: v
                    for k, v in {"target_customer": "Student developers", "estimated_hours": 20}.items()
                    if k in pending["fields"]
                }
            )
            action = "approve" if run["status"] == "WAITING_APPROVAL" else "answer"
            client.post(f"/runs/{run_id}/{action}", json=body).raise_for_status()
        elif run["status"] not in ("QUEUED", "RUNNING"):
            return run
        time.sleep(1)
    raise TimeoutError("Revision diagnostic exceeded fifteen minutes")


def events(client: httpx.Client, run_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/runs/{run_id}/events")
    response.raise_for_status()
    values = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return [v for v in values if "kind" in v]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18092/api")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=30, trust_env=False) as client:
        client.get("/ready").raise_for_status()
        client.post(
            "/auth/register",
            json={
                "email": f"revision-{secrets.token_hex(8)}@example.invalid",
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
        idea = {
            "title": "open source workflow automation n8n Activepieces Zapier",
            "text": "A workflow helper connecting existing developer tools.",
            "target_customer": "Student developers",
            "estimated_hours": 1000,
            "niche": "general",
        }
        runs = []
        for _ in range(2):
            response = client.post("/validate", json=idea, headers={"Idempotency-Key": secrets.token_hex(16)})
            response.raise_for_status()
            run = settled(client, response.json()["run_id"])
            assert run["status"] == "SUCCEEDED" and run["result"]["verdict"] == "NO-GO"
            runs.append(run)
        hits = [
            e["data"]["stage"]
            for e in events(client, runs[1]["run_id"])
            if e["kind"] == "cache" and e["data"].get("hit")
        ]
        assert "retrieval" in hits and "verdict" in hits, f"Expected real Redis hits, observed {hits}"
        base = runs[0]
        headers = {"Idempotency-Key": secrets.token_hex(16)}
        body = {"base_run_id": base["run_id"], "idea": {**idea, "estimated_hours": 20}}
        response = client.post(f"/ideas/{base['idea_id']}/whatif", json=body, headers=headers)
        response.raise_for_status()
        repeated = client.post(f"/ideas/{base['idea_id']}/whatif", json=body, headers=headers)
        repeated.raise_for_status()
        assert response.json()["run_id"] == repeated.json()["run_id"]
        second = settled(client, response.json()["run_id"])
        assert second["status"] == "SUCCEEDED" and second["version"] == 2
        recorded = client.get(f"/runs/{second['run_id']}/evaluation")
        recorded.raise_for_status()
        assert recorded.json()["idea"]["estimated_hours"] == 20
        citation = second["result"]["evidence"][0]["evidence_id"]
        challenge = {
            "base_run_id": second["run_id"],
            "dimension": "demand_pain",
            "objection": "This unsupported objection supplies no fact contradicting the cited source.",
            "evidence_ids": [citation],
        }
        response = client.post(
            f"/ideas/{base['idea_id']}/challenge",
            json=challenge,
            headers={"Idempotency-Key": secrets.token_hex(16)},
        )
        response.raise_for_status()
        third = settled(client, response.json()["run_id"])
        assert third["status"] == "SUCCEEDED" and third["version"] == 3
        checked = client.get(f"/runs/{third['run_id']}/evaluation")
        checked.raise_for_status()
        assert checked.json()["challenge"]["status"] in ("unverified", "defended")
        assert third["result"]["scores"] == second["result"]["scores"]
        original = client.get(f"/runs/{base['run_id']}")
        original.raise_for_status()
        assert original.json()["result"] == base["result"]
        comparison = client.get("/compare", params={"left": runs[1]["run_id"], "right": second["run_id"]})
        comparison.raise_for_status()
        assert all(len(comparison.json()[side]["result"]["scores"]) == 6 for side in ("left", "right"))
        versions = client.get(f"/ideas/{base['idea_id']}/versions")
        versions.raise_for_status()
        assert [v["version"] for v in versions.json()] == [1, 2, 3]
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(
                {
                    "scope": (
                        "Actual UI-proxy/local-cluster revision diagnostic; "
                        "AI-authored inputs, not held-out evaluation"
                    ),
                    "base": {"run_id": base["run_id"], "verdict": base["result"]["verdict"]},
                    "cache_hit_stages": hits,
                    "cache_scope": (
                        "Retrieval/verdict verified live; valid-score reuse covered by fixtures, "
                        "not claimed for this base-model run"
                    ),
                    "whatif": {
                        "run_id": second["run_id"],
                        "version": second["version"],
                        "verdict": second["result"]["verdict"],
                        "retry_same_run": True,
                    },
                    "challenge": {
                        "run_id": third["run_id"],
                        "version": third["version"],
                        "outcome": checked.json()["challenge"],
                        "scores_unchanged": True,
                    },
                    "original_unchanged": True,
                    "history_versions": [v["version"] for v in versions.json()],
                    "comparison_dimensions": 6,
                    "credentials": "Generated in memory and omitted",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    "cache_hits": hits,
                    "whatif_verdict": second["result"]["verdict"],
                    "challenge": checked.json()["challenge"]["status"],
                    "versions": [1, 2, 3],
                }
            )
        )


if __name__ == "__main__":
    main()
