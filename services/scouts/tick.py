"""Daily schedule trigger; M4 performs collection and exposes the resulting job state."""

import json
import os

import httpx


def main() -> None:
    with httpx.Client(timeout=15, trust_env=False) as client:
        response = client.post(
            os.environ.get("SCOUTS_URL", "http://scouts:8000") + "/collect",
            headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
            json={"github_pages": 4, "hn_items": 120},
        )
        if response.status_code == 409:
            print(json.dumps({"status": "already-running"}))
            return
        response.raise_for_status()
        print(json.dumps(response.json()))


if __name__ == "__main__":
    main()
