"""Scheduled source-only drift check; makes no KB mutation or model call."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx

from jobs.ingestion.run import validate_snapshot
from jobs.ingestion_drift import persist_report


def main() -> None:
    with httpx.Client(
        timeout=90, trust_env=False, headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]}
    ) as client:
        response = client.get(os.environ.get("SCOUTS_URL", "http://scouts:8000") + "/snapshot")
        response.raise_for_status()
    value = response.json()
    cards = validate_snapshot(value["cards"], value["manifest"])
    result = persist_report(
        cards,
        Path("data/snapshots/public-cards.jsonl"),
        Path(os.environ.get("DRIFT_POLICY", "config/ingestion-drift-v1.json")),
        Path(os.environ.get("DRIFT_REPORT_DIR", "/data/drift")),
        datetime.now(UTC),
        value["manifest"]["sha256"],
    )
    print(json.dumps(result), flush=True)
    if not result["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
