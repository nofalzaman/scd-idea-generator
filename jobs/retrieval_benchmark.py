"""Rebuild the committed corpus and measure the declared-human retrieval benchmark."""

import argparse
import json
from pathlib import Path

from jobs.ingestion.run import validate_snapshot
from services.kb.embedding import DEFAULT_PATH, LocalEmbedding
from services.kb.evaluate import Query, evaluate, regression_pass
from services.kb.index import Index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=Path, default=Path("eval/retrieval/human-queries.jsonl"))
    parser.add_argument("--baseline", type=Path, default=Path("eval/retrieval/baseline.json"))
    parser.add_argument("--output", type=Path, default=Path("outputs/retrieval-candidate.json"))
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--record-baseline", action="store_true")
    args = parser.parse_args()
    if not args.queries.is_file():
        raise SystemExit("FILL: the students must supply twenty handwritten retrieval queries")
    queries = [
        Query.model_validate_json(line)
        for line in args.queries.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(queries) < 20:
        raise SystemExit("FILL: at least twenty genuinely handwritten queries are required")
    if args.record_baseline and args.baseline.exists():
        raise SystemExit(
            "Refuse to overwrite an existing baseline; rebaselining requires a reviewed decision"
        )
    if not args.record_baseline and not args.baseline.is_file():
        raise SystemExit("FILL: record the first reviewed human-query baseline before comparison")
    source = Path("data/snapshots/public-cards.jsonl")
    manifest = json.loads(source.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    cards = validate_snapshot(rows, manifest)
    index = Index("sqlite:///outputs/retrieval-eval.sqlite", LocalEmbedding(args.model_dir))
    index.ingest(cards)
    result = evaluate(index, queries)
    result["source_sha256"] = manifest["sha256"]
    passed = (
        True
        if args.record_baseline
        else regression_pass(result, json.loads(args.baseline.read_text(encoding="utf-8")))
    )
    result["regression_pass"] = None if args.record_baseline else passed
    result["initial_baseline_recorded"] = args.record_baseline
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.record_baseline:
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        args.baseline.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"query_count": result["query_count"], "metrics": result["metrics"], "pass": passed}))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
