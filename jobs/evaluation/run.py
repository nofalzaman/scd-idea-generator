"""Run real local models sequentially and persist experimental regression evidence."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jobs.scoring_regression import regression

MODELS = (("base", "scd-qwen-base:experiment-v1"), ("tuned", "scd-qwen-tuned:experiment-v1"))


def run_evaluation(root: Path, run_id: str, url: str) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("Unsafe evaluation run ID")
    output = root / run_id
    output.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "run_id": run_id,
        "source_commit": os.environ.get("SOURCE_COMMIT", "unknown"),
        "started_at": datetime.now(UTC).isoformat(),
        "status": "running",
        "release_ready": False,
        "scope": "Real local scoring regression only; human whole-idea verdict evaluation remains pending",
        "results": {},
    }

    def save() -> None:
        (output / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    save()
    try:
        for kind, model in MODELS:
            destination = output / kind
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "jobs.local_scoring_benchmark",
                    "--model",
                    model,
                    "--url",
                    url,
                    "--out",
                    str(destination),
                ],
                check=True,
            )
            candidate = json.loads((destination / "report.json").read_text(encoding="utf-8"))
            baseline = json.loads(
                Path(f"docs/evidence/scoring/budget-refresh-20261205/{kind}-report.json").read_text(
                    encoding="utf-8"
                )
            )
            result = regression(baseline, candidate)
            report["results"][kind] = result
            (output / (kind + "-regression.json")).write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8"
            )
            save()
        report["regression_pass"] = all(r["pass"] for r in report["results"].values())
        report["status"] = "complete"
        report["files_sha256"] = {
            str(p.relative_to(output)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in output.rglob("report.json")
        }
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
        raise
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        save()
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out-root", type=Path, default=Path(os.environ.get("EVAL_OUTPUT_DIR", "/data/evaluation"))
    )
    parser.add_argument(
        "--run-id",
        default=os.environ.get("RUN_ID")
        or datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8],
    )
    parser.add_argument("--url", default=os.environ.get("OLLAMA_URL", "http://host.minikube.internal:11434"))
    args = parser.parse_args()
    report = run_evaluation(args.out_root, args.run_id, args.url)
    print(json.dumps(report, indent=2), flush=True)
    if not report["regression_pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
