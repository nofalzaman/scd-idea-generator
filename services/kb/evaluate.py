"""Human-query retrieval evaluation; refuses blank/generated benchmark declarations."""

import argparse
import hashlib
import json
import math
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import Field

from services.kb.embedding import DEFAULT_PATH, LocalEmbedding
from services.kb.index import Index
from shared.contracts import Contract


class Query(Contract):
    id: str = Field(min_length=1, max_length=80)
    question: str = Field(min_length=8, max_length=4000)
    expected_card_ids: list[str] = Field(min_length=1)
    rationale: str = Field(min_length=8, max_length=4000)
    author: str = Field(min_length=2, max_length=120)
    authorship: Literal["human"]


def evaluate(index: Index, queries: list[Query], minimum: int = 20) -> dict[str, Any]:
    if len(queries) < minimum:
        raise ValueError(f"At least {minimum} genuinely handwritten queries are required")
    if len({query.id for query in queries}) != len(queries) or len(
        {query.question.casefold().strip() for query in queries}
    ) != len(queries):
        raise ValueError("Query IDs and questions must be distinct")
    known = {card["id"] for card in index.catalog()}
    rows = []
    for query in queries:
        gold = set(query.expected_card_ids)
        if not gold.issubset(known):
            raise ValueError(f"{query.id} references a card outside this snapshot")
        started = time.perf_counter()
        result = index.search(query.question, limit=5)
        latency = time.perf_counter() - started
        ranking = [evidence["card_id"] for evidence in result["evidence"]]
        ranks = [rank + 1 for rank, identifier in enumerate(ranking) if identifier in gold]
        dcg = sum(1 / math.log2(rank + 1) for rank in ranks)
        ideal = sum(1 / math.log2(rank + 2) for rank in range(min(5, len(gold))))
        rows.append(
            {
                "id": query.id,
                "returned": ranking,
                "gold": sorted(gold),
                "recall_at_3": len(gold.intersection(ranking[:3])) / len(gold),
                "recall_at_5": len(gold.intersection(ranking)) / len(gold),
                "mrr": 1 / ranks[0] if ranks else 0,
                "ndcg_at_5": dcg / ideal,
                "covered": bool(ranks),
                "seconds": latency,
            }
        )
    metrics = {
        name: float(np.mean([row[name] for row in rows]))
        for name in ["recall_at_3", "recall_at_5", "mrr", "ndcg_at_5", "covered"]
    }
    metrics.update(
        latency_p50_seconds=float(np.percentile([row["seconds"] for row in rows], 50)),
        latency_p95_seconds=float(np.percentile([row["seconds"] for row in rows], 95)),
    )
    digest = hashlib.sha256(
        json.dumps([q.model_dump() for q in queries], sort_keys=True).encode()
    ).hexdigest()
    return {
        "query_hash": digest,
        "query_count": len(queries),
        "authorship": "declared human",
        "snapshot": index.snapshot(),
        "metrics": metrics,
        "rows": rows,
        "measured_at": datetime.now(UTC).isoformat(),
    }


def regression_pass(candidate: dict[str, Any], baseline: dict[str, Any]) -> bool:
    if baseline["query_hash"] != candidate["query_hash"]:
        raise ValueError("A regression comparison must use the same human query set")
    current, previous = candidate["metrics"]["recall_at_5"], baseline["metrics"]["recall_at_5"]
    if not math.isfinite(current) or not math.isfinite(previous):
        raise ValueError("Retrieval scores must be finite")
    return bool(current >= previous)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    queries = [
        Query.model_validate_json(line)
        for line in args.queries.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    index = Index(
        os.environ.get("DATABASE_URL", "sqlite:///data/runtime/kb.sqlite"),
        LocalEmbedding(Path(os.environ.get("EMBED_MODEL_DIR", str(DEFAULT_PATH)))),
    )
    result = evaluate(index, queries)
    passed = True
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        passed = regression_pass(result, baseline)
    result["regression_pass"] = passed
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"metrics": result["metrics"], "pass": passed}))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
