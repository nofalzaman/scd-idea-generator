"""Resumable M5 scoring benchmark. Human labels are never sent in model requests."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from typing import cast

import httpx

from jobs.scoring_evaluation import Prediction, compare_scores, read_examples, verify_corpus
from shared.contracts import IdeaCard
from shared.scoring import ROLES, Role, ScoreReply, ScoreRequest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--examples", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--tools-url", default="http://127.0.0.1:18805")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--pause", type=float, default=5)
    args = parser.parse_args()
    if args.pause < 0:
        raise ValueError("Pause must be nonnegative")
    token = os.environ.get("SERVICE_TOKEN")
    if not token:
        raise ValueError("SERVICE_TOKEN is required for the internal M5 endpoint")
    rows = read_examples(args.examples)
    cards = [
        IdeaCard.model_validate_json(line)
        for line in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(rows, cards)
    if any(row.human is None for row in rows):
        raise ValueError("Every benchmark row needs a human review")
    args.out.mkdir(parents=True, exist_ok=True)
    identity = hashlib.sha256(args.examples.read_bytes()).hexdigest()
    meta = args.out / "inputs.json"
    with httpx.Client(
        base_url=args.tools_url, headers={"X-Service-Token": token}, timeout=15, trust_env=False
    ) as client:
        metadata = client.get("/score-hosted/metadata")
        metadata.raise_for_status()
        provider_identity = metadata.json()
    if not isinstance(provider_identity, dict) or provider_identity.get("model") != args.model:
        raise ValueError("Hosted scoring identity unavailable or model mismatch")
    if not all(
        isinstance(provider_identity.get(key), str) and provider_identity[key]
        for key in ("prompt_version", "rubrics_digest", "implementation_digest")
    ):
        raise ValueError("Incomplete hosted scoring identity")
    expected = {"examples_sha256": identity, "model": args.model, "provider_identity": provider_identity}
    if meta.exists() and json.loads(meta.read_text(encoding="utf-8")) != expected:
        raise ValueError(
            "Resume inputs/model/prompt differ from the saved benchmark; use a new output directory"
        )
    meta.write_text(json.dumps(expected, indent=2), encoding="utf-8")
    cached = {}
    cache_file = args.out / "responses.jsonl"
    if cache_file.exists():
        for line in cache_file.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            cached[item["request_sha256"]] = item
    predictions = []
    calls = 0
    interrupted = None
    with httpx.Client(
        base_url=args.tools_url, headers={"X-Service-Token": token}, timeout=150, trust_env=False
    ) as client:
        for row in rows:
            role = next(role for role, dimensions in ROLES.items() if row.dimension in dimensions)
            request = ScoreRequest(
                role=cast(Role, role), idea=row.idea, profile=row.profile, evidence=row.evidence
            )
            body = request.model_dump(mode="json")
            digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            saved = cached.get(digest)
            if saved is None:
                if calls:
                    time.sleep(args.pause)
                started = time.perf_counter()
                try:
                    response = client.post("/score-hosted", json=body)
                    response.raise_for_status()
                    reply = ScoreReply.model_validate(response.json())
                except (httpx.HTTPError, ValueError):
                    interrupted = "Hosted request failed; saved progress can be resumed"
                    break
                elapsed = (time.perf_counter() - started) * 1000
                calls += 1
                if reply.error:
                    (args.out / "last-failure.json").write_text(
                        json.dumps(
                            {
                                "request_sha256": digest,
                                "error": reply.error,
                                "validation_errors": reply.validation_errors,
                                "attempts": reply.attempts,
                                "categories": [h.get("error") for h in reply.call_history],
                            },
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    interrupted = (
                        "Hosted provider failed validation or reached a quota; saved progress can be resumed"
                    )
                    break
                if any(score.model != args.model for score in reply.scores):
                    raise ValueError("Hosted model identity differs from the requested benchmark identity")
                saved = {
                    "request_sha256": digest,
                    "reply": reply.model_dump(mode="json"),
                    "latency_ms": elapsed,
                }
                with cache_file.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(saved) + "\n")
                cached[digest] = saved
            reply = ScoreReply.model_validate(saved["reply"])
            if any(score.features.get("hosted_identity") != provider_identity for score in reply.scores):
                raise ValueError("Hosted scoring identity changed; refuse mixed-prompt evaluation")
            score = next(score for score in reply.scores if score.dimension == row.dimension)
            predictions.append(
                Prediction(
                    example_id=row.example_id,
                    model=args.model,
                    raw_output=score.model_dump_json(),
                    latency_ms=saved["latency_ms"],
                    cost_usd=None,
                )
            )
            print(json.dumps({"example_id": row.example_id, "completed": len(predictions)}), flush=True)
    (args.out / "predictions.jsonl").write_text(
        "".join(p.model_dump_json() + "\n" for p in predictions), encoding="utf-8", newline="\n"
    )
    report = compare_scores(rows, predictions, [args.model])
    report.update(expected)
    report["interruption"] = interrupted
    report["new_role_requests"] = calls
    report["saved_role_responses"] = len(cached)
    report["latency_scope"] = "Round-trip role-call latency associated with each returned dimension"
    (args.out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if interrupted:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
