"""Frozen-context local verdict diagnostic; human decisions never enter model inputs."""

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from jobs.local_scoring_benchmark import model_digest
from jobs.scoring_evaluation import VerdictCase, verdict_comparison
from jobs.verdict_review import ReviewCase, read, validate_frozen
from services.scorer.api import PROMPT_VERSION, LocalScorer
from services.verdict.engine import Engine
from shared.contracts import VerdictInput
from shared.scoring import ROLES, Role, ScoreRequest, abstain


def evaluate_case(case: ReviewCase, scorer: LocalScorer, model: str) -> dict[str, Any]:
    features: dict[str, Any] = {
        "n_sources": len({e.independent_source for e in case.evidence}),
        "n_platforms": len({e.source for e in case.evidence}),
        "available_person_hours": case.profile.available_hours,
        "student_estimated_hours": case.idea.estimated_hours,
        "source_type": "Public descriptions; not proof of customer demand",
    }
    needs_model = (
        features["n_sources"] >= 3
        and features["n_platforms"] >= 2
        and case.idea.estimated_hours is not None
        and case.idea.estimated_hours <= case.profile.available_hours
    )
    scores, observations = [], []
    start = time.perf_counter()
    for role in ROLES:
        request = ScoreRequest(
            role=cast(Role, role),
            idea=case.idea,
            profile=case.profile,
            evidence=case.evidence,
            features=features,
        )
        if needs_model:
            reply = scorer.score(request)
            scores.extend(reply.scores)
            observations.append({"role": role, "reply": reply.model_dump(mode="json")})
        else:
            scores.extend(abstain(request, "Deterministic evidence or effort gate; no model call", model))
    value = VerdictInput(
        idea_id=case.idea_id,
        run_id=f"diagnostic-{case.idea_id}",
        profile=case.profile,
        evidence=case.evidence,
        scores=scores,
        facts=case.facts,
    )
    return {
        "idea_id": case.idea_id,
        "model": model,
        "features": features,
        "verdict": Engine().evaluate(value).model_dump(mode="json"),
        "model_called": needs_model,
        "observations": observations,
        "latency_ms": (time.perf_counter() - start) * 1000,
        "cost_usd": None,
        "cost_measured": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=Path("eval/scoring/verdict-review-cases.jsonl"))
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    url = urlsplit(args.url)
    if url.scheme != "http" or url.hostname != "127.0.0.1" or url.username or url.password:
        raise ValueError("Only explicit loopback Ollama without URL credentials is supported")
    if len(set(args.models)) != len(args.models) or not 1 <= len(args.models) <= 3:
        raise ValueError("One to three distinct local models required")
    cases = read(args.cases)
    validate_frozen(read(args.reference), cases)
    if not cases or len(cases) > 12 or any(c.reconciled is None for c in cases):
        raise ValueError("At most twelve completely reconciled frozen cases required")
    args.out.mkdir(parents=True, exist_ok=False)
    identity: dict[str, Any] = {
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "benchmark_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "engine_sha256": hashlib.sha256(Path("services/verdict/engine.py").read_bytes()).hexdigest(),
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "reference_sha256": hashlib.sha256(args.reference.read_bytes()).hexdigest(),
        "config_sha256": hashlib.sha256(Path("config/verdict-v1.json").read_bytes()).hexdigest(),
        "scorer_sha256": hashlib.sha256(Path("services/scorer/api.py").read_bytes()).hexdigest(),
        "prompt_version": PROMPT_VERSION,
        "model_digests": {model: model_digest(args.url, model) for model in args.models},
        "scope": "Exploratory-label diagnostic against unchanged official M11; not rubric acceptance",
        "hosted_calls": 0,
        "threshold_tuning_performed": False,
        "release_ready": False,
    }
    (args.out / "identity.json").write_text(
        json.dumps(identity, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    predictions: dict[str, dict[str, str]] = {}
    for model in args.models:
        scorer = LocalScorer(args.url, model)
        predictions[model] = {}
        for case in cases:
            if model_digest(args.url, model) != identity["model_digests"][model]:
                raise ValueError("Model changed during diagnostic")
            result = evaluate_case(case, scorer, model)
            if model_digest(args.url, model) != identity["model_digests"][model]:
                raise ValueError("Model changed during diagnostic")
            with (args.out / "journal.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(result) + "\n")
            predictions[model][case.idea_id] = result["verdict"]["verdict"]
            print(
                json.dumps({"model": model, "case": case.idea_id, "called": result["model_called"]}),
                flush=True,
            )
    # Parse typed decisions for the existing comparison routine.
    from shared.contracts import Decision

    outcomes = {model: {key: Decision(v) for key, v in rows.items()} for model, rows in predictions.items()}
    report = verdict_comparison(cast(list[VerdictCase], cases), outcomes)
    report.update(identity)
    (args.out / "predictions.json").write_text(
        json.dumps(predictions, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (args.out / "comparison.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
