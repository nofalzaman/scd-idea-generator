"""Frozen local Ollama benchmark; no human labels enter model requests."""

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any, cast

import httpx

from jobs.scoring_evaluation import Prediction, compare_scores, read_examples, strict_json, verify_corpus
from services.scorer.api import PROMPT_VERSION, LocalScorer
from shared.contracts import IdeaCard
from shared.scoring import ROLES, Role, ScoreReply, ScoreRequest


def model_digest(url: str, model: str) -> str:
    with httpx.Client(base_url=url, timeout=15, trust_env=False) as client:
        response = client.get("/api/tags")
        response.raise_for_status()
    found = [r["digest"] for r in response.json()["models"] if r["name"] == model]
    if len(found) != 1 or len(found[0]) != 64:
        raise ValueError("Exact installed model name and digest required")
    return str(found[0])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--examples", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = read_examples(args.examples)
    cards = [
        IdeaCard.model_validate_json(line)
        for line in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(rows, cards)
    if not rows or any(r.human is None for r in rows):
        raise ValueError("Reviewed held-out rows required")
    digest = model_digest(args.url, args.model)
    identity = {
        "model": args.model,
        "model_digest": digest,
        "prompt_version": PROMPT_VERSION,
        "examples_sha256": hashlib.sha256(args.examples.read_bytes()).hexdigest(),
        "implementation_digest": hashlib.sha256(Path("services/scorer/api.py").read_bytes()).hexdigest(),
        "rubrics_digest": hashlib.sha256(
            b"".join(p.read_bytes() for p in sorted(Path("rubrics").glob("*.json")))
        ).hexdigest(),
        "evaluation_scope": "Post-calibration comparison; original pre-calibration Gemini result retained",
    }
    args.out.mkdir(parents=True, exist_ok=True)
    metadata = args.out / "inputs.json"
    if metadata.exists() and json.loads(metadata.read_text()) != identity:
        raise ValueError("Resume identity changed; choose a new directory")
    metadata.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    cache_path = args.out / "responses.jsonl"
    cache: dict[str, Any] = {}
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            saved = json.loads(line)
            if saved["request_sha256"] in cache:
                raise ValueError("Duplicate role journal entry")
            cache[saved["request_sha256"]] = saved
    scorer = LocalScorer(args.url, args.model)
    predictions = []
    for row in rows:
        role = next(role for role, dimensions in ROLES.items() if row.dimension in dimensions)
        request = ScoreRequest(
            role=cast(Role, role), idea=row.idea, profile=row.profile, evidence=row.evidence
        )
        key = hashlib.sha256(json.dumps(request.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        if key not in cache:
            if model_digest(args.url, args.model) != digest:
                raise ValueError("Model changed during benchmark")
            start = time.perf_counter()
            reply = scorer.score(request)
            saved = {
                "request_sha256": key,
                "reply": reply.model_dump(mode="json"),
                "latency_ms": (time.perf_counter() - start) * 1000,
            }
            with cache_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(saved) + "\n")
            cache[key] = saved
        saved = cache[key]
        reply = ScoreReply.model_validate(saved["reply"])
        score = next(s for s in reply.scores if s.dimension == row.dimension)
        predictions.append(
            Prediction(
                example_id=row.example_id,
                model=args.model,
                raw_output=score.model_dump_json(),
                latency_ms=saved["latency_ms"],
                error=reply.error,
                cost_usd=None,
            )
        )
        (args.out / "predictions.jsonl").write_text(
            "".join(p.model_dump_json() + "\n" for p in predictions), encoding="utf-8", newline="\n"
        )
        print(
            json.dumps(
                {"model": args.model, "completed": len(predictions), "role_failed": bool(reply.error)}
            ),
            flush=True,
        )
    report = compare_scores(rows, predictions, [args.model])
    attempts = [h for saved in cache.values() for h in saved["reply"]["call_history"]]
    raw_json_valid = 0
    for attempt in attempts:
        try:
            strict_json(attempt.get("raw_response") or "")
            raw_json_valid += 1
        except (ValueError, TypeError):
            pass
    report.update(identity)
    report.update(
        saved_role_calls=len(cache),
        provider_attempts=len(attempts),
        raw_attempt_valid_json=raw_json_valid,
        validated_role_failures=sum(bool(s["reply"]["error"]) for s in cache.values()),
        latency_scope="Round-trip role latency (including bounded retry), associated with each dimension",
        cost_scope="Electricity and hardware cost unmeasured; no hosted fallback used",
    )
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
