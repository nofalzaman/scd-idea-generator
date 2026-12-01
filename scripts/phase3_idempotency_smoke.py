"""Exercise the browser's actual retry header against the deployed PostgreSQL stack."""

import argparse
import json
import secrets
import time
from pathlib import Path

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18092/api")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=20, trust_env=False) as client:
        client.get("/ready").raise_for_status()
        client.post(
            "/auth/register",
            json={
                "email": f"retry-diagnostic-{secrets.token_hex(8)}@example.invalid",
                "password": secrets.token_urlsafe(24),
            },
        ).raise_for_status()
        client.put(
            "/profile",
            json={
                "skills": ["python"],
                "hours_per_week": 2,
                "weeks_available": 2,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": [],
            },
        ).raise_for_status()
        idea = {
            "title": "open source workflow automation n8n Activepieces Zapier",
            "text": "A workflow helper connecting existing developer tools.",
            "target_customer": "Small teams",
            "estimated_hours": 1000,
        }
        headers = {"Idempotency-Key": secrets.token_hex(16)}
        first = client.post("/validate", json=idea, headers=headers)
        first.raise_for_status()
        identifier = first.json()["run_id"]
        assert len(identifier) <= 60
        second = client.post("/validate", json=idea, headers=headers)
        second.raise_for_status()
        assert second.json()["run_id"] == identifier
        conflict = client.post(
            "/validate", json={**idea, "text": str(idea["text"]) + " Changed scope."}, headers=headers
        )
        assert conflict.status_code == 409
        final = None
        for _ in range(30):
            response = client.get(f"/runs/{identifier}")
            response.raise_for_status()
            final = response.json()
            if final["status"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(1)
        assert final is not None and final["status"] == "SUCCEEDED"
        assert not final["result"]["synthetic"]
        versions = client.get(f"/ideas/{first.json()['idea_id']}/versions")
        versions.raise_for_status()
        assert len(versions.json()) == 1
    report = {
        "scope": "Actual deployed UI proxy / PostgreSQL; artificial account and diagnostic idea",
        "first_http": first.status_code,
        "repeat_http": second.status_code,
        "same_run_on_retry": True,
        "changed_input_http": conflict.status_code,
        "run_id": identifier,
        "run_id_length": len(identifier),
        "idea_versions": 1,
        "status": final["status"],
        "verdict": final["result"]["verdict"],
        "synthetic": final["result"]["synthetic"],
        "credentials": "Generated in memory and omitted from evidence",
        "limitation": "Request/data-integrity smoke, not held-out model evaluation",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
