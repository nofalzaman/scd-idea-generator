"""Compare local nightly metrics with a frozen experimental baseline, not release acceptance."""

import argparse
import json
from pathlib import Path
from typing import Any


def regression(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    for key in (
        "model",
        "model_digest",
        "prompt_version",
        "examples_sha256",
        "implementation_digest",
        "rubrics_digest",
    ):
        if baseline.get(key) != candidate.get(key) or not baseline.get(key):
            raise ValueError("Changed benchmark identity: " + key)
    model = baseline["model"]
    before, after = baseline["models"][model], candidate["models"][model]
    if not after["complete"] or after["missing"] != 0 or after["expected"] != before["expected"]:
        raise ValueError("Incomplete nightly evaluation")
    metrics = (
        "valid_schema_rate",
        "valid_evidence_response_rate",
        "numeric_coverage",
        "within_one_all_numeric_labels",
        "correct_abstention_rate",
    )
    checks = {
        key: {
            "baseline": before[key],
            "candidate": after[key],
            "pass": after[key] is not None and before[key] is not None and after[key] >= before[key],
        }
        for key in metrics
    }
    return {
        "pass": all(check["pass"] for check in checks.values()),
        "checks": checks,
        "scope": "No regression against this experimental baseline; not a scoring quality or release pass",
        "release_ready": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = regression(
        json.loads(args.baseline.read_text(encoding="utf-8")),
        json.loads(args.candidate.read_text(encoding="utf-8")),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
