"""Bounded, resumable hosted draft labels. No human labels enter model requests."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, cast

import httpx

from jobs.prepare_scoring_data import check_separation
from jobs.scoring_evaluation import DraftScore, Example, read_examples, readiness, verify_corpus
from shared.contracts import IdeaCard
from shared.scoring import ROLES, Role, ScoreReply, ScoreRequest, validate_scores


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def run(
    rows: list[Example],
    held: list[Example],
    client: httpx.Client,
    out: Path,
    model: str,
    pause: float = 10,
    max_attempts: int = 400,
) -> dict[str, Any]:
    check_separation(rows, held)
    if not rows or any(
        row.human is not None or row.draft is not None or row.origin != "ai_draft" for row in rows
    ):
        raise ValueError("Require unlabelled AI candidates; human labels must remain reserved")
    if pause < 0 or not 2 <= max_attempts <= 400:
        raise ValueError("Use nonnegative pacing and a provider-attempt cap from 2 through 400")
    response = client.get("/score-hosted/metadata")
    response.raise_for_status()
    identity = response.json()
    if (
        not isinstance(identity, dict)
        or identity.get("model") != model
        or not all(
            isinstance(identity.get(key), str) and identity[key]
            for key in ("prompt_version", "rubrics_digest", "implementation_digest")
        )
    ):
        raise ValueError("Complete deployed hosted identity is required")
    meta = {
        "candidate_sha256": digest([row.model_dump(mode="json") for row in rows]),
        "held_out_sha256": digest([row.model_dump(mode="json") for row in held]),
        "provider_identity": identity,
        "max_provider_attempts": max_attempts,
    }
    out.mkdir(parents=True, exist_ok=True)
    path = out / "inputs.json"
    if path.exists() and json.loads(path.read_text(encoding="utf-8")) != meta:
        raise ValueError("Resume inputs or provider identity changed")
    path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    journal = out / "calls.jsonl"
    calls = (
        [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
        if journal.exists()
        else []
    )
    charged = sum(item["attempts_charged"] for item in calls)
    cached = {item["request_sha256"]: item["reply"] for item in calls if item.get("success")}
    tried: set[str] = set()
    requests_this_run = 0
    stopped = None
    for row in rows:
        role = next(name for name, dims in ROLES.items() if row.dimension in dims)
        request = ScoreRequest(
            role=cast(Role, role), idea=row.idea, profile=row.profile, evidence=row.evidence
        )
        body = request.model_dump(mode="json")
        key = digest(body)
        if key in cached or key in tried:
            continue
        if charged + 2 > max_attempts:
            stopped = "provider_attempt_budget_exhausted"
            break
        if requests_this_run:
            time.sleep(pause)
        tried.add(key)
        started = time.perf_counter()
        item: dict[str, Any] = {"request_sha256": key, "success": False, "attempts_charged": 2}
        quota = False
        try:
            result = client.post("/score-hosted", json=body)
            quota = result.status_code == 429
            result.raise_for_status()
            reply = ScoreReply.model_validate(result.json())
            if reply.attempts > 2:
                raise ValueError("Hosted endpoint exceeded its per-request attempt bound")
            item["attempts_charged"] = max(1, reply.attempts)
            item["reply"] = reply.model_dump(mode="json")
            quota = any(h.get("provider_status") == 429 for h in reply.call_history)
            if not reply.error:
                validate_scores(request, reply.scores)
                if any(
                    s.model != model or s.features.get("hosted_identity") != identity for s in reply.scores
                ):
                    stopped = "provider_identity_changed"
                else:
                    item["success"] = True
                    cached[key] = item["reply"]
        except (httpx.HTTPError, ValueError):
            item["failure"] = "transport_or_validation_error"
        item["latency_ms"] = (time.perf_counter() - started) * 1000
        with journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item) + "\n")
        charged += item["attempts_charged"]
        requests_this_run += 1
        print(
            json.dumps(
                {
                    "role_requests_saved": len(cached),
                    "provider_attempts_charged": charged,
                    "latest_success": item["success"],
                }
            ),
            flush=True,
        )
        if quota:
            stopped = "provider_quota_error"
        if stopped:
            break
    labelled = []
    for row in rows:
        role = next(name for name, dims in ROLES.items() if row.dimension in dims)
        request = ScoreRequest(
            role=cast(Role, role), idea=row.idea, profile=row.profile, evidence=row.evidence
        )
        saved = cached.get(digest(request.model_dump(mode="json")))
        copy = row.model_copy(deep=True)
        if saved:
            reply = ScoreReply.model_validate(saved)
            validate_scores(request, reply.scores)
            if any(s.model != model or s.features.get("hosted_identity") != identity for s in reply.scores):
                raise ValueError("Saved result identity differs from deployed provider")
            score = next(s for s in reply.scores if s.dimension == row.dimension)
            copy.draft = DraftScore(
                provider_model=model, score=score.score, evidence_ids=score.evidence_ids, reason=score.reason
            )
        labelled.append(copy)
    target = out / "training-labelled.jsonl"
    target.write_text(
        "".join(row.model_dump_json() + "\n" for row in labelled), encoding="utf-8", newline="\n"
    )
    count = sum(row.draft is not None for row in labelled)
    report = {
        **meta,
        "expected_rows": len(rows),
        "labelled_rows": count,
        "complete": count == len(rows),
        "provider_attempts_charged": charged,
        "role_responses_saved": len(cached),
        "requests_this_run": requests_this_run,
        "stopped": stopped,
        "output_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "readiness": readiness(labelled, held),
        "cost_usd": None,
        "scope": "AI draft labels, not human checks. Transport failures reserve two attempts. "
        "Readiness coverage is a data check, not a model-quality claim.",
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, default=Path("eval/scoring/training-candidates.jsonl"))
    parser.add_argument("--held-out", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tools-url", default="http://127.0.0.1:18805")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--pause", type=float, default=10)
    parser.add_argument("--max-attempts", type=int, default=400)
    args = parser.parse_args()
    rows, held = read_examples(args.candidates), read_examples(args.held_out)
    cards = [
        IdeaCard.model_validate_json(line)
        for line in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(rows + held, cards)
    with httpx.Client(
        base_url=args.tools_url,
        timeout=150,
        trust_env=False,
        headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
    ) as client:
        report = run(rows, held, client, args.out, args.model, args.pause, args.max_attempts)
    print(json.dumps(report, indent=2), flush=True)
    if not report["complete"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
