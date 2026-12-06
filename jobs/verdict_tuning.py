"""Offline, in-sample M11 settings search; frozen scores and gates are never relaxed."""

import argparse
import csv
import hashlib
import itertools
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobs.scoring_evaluation import VerdictCase, verdict_comparison
from jobs.verdict_review import read, validate_frozen
from services.verdict.engine import DIMENSIONS, Engine, EngineConfig, load_config, weight_variants
from shared.contracts import Decision, Goal, Verdict, VerdictInput


@dataclass(frozen=True)
class Observation:
    model: str
    value: VerdictInput
    human: Decision


def digest(path: Path, *, source: bool = False) -> str:
    raw = path.read_bytes()
    return hashlib.sha256(raw.replace(b"\r\n", b"\n") if source else raw).hexdigest()


def load_observations(cases: Path, journal: Path, provenance: Path, reference: Path) -> list[Observation]:
    packet = read(cases)
    validate_frozen(read(reference), packet)
    metadata = json.loads(provenance.read_text(encoding="utf-8"))
    for key, path, source in (
        ("cases_sha256", cases, False),
        ("public_journal_sha256", journal, False),
        ("config_sha256", Path("config/verdict-v1.json"), False),
        ("engine_sha256", Path("services/verdict/engine.py"), True),
    ):
        if metadata.get(key) != digest(path, source=source):
            raise ValueError("Recorded experiment identity differs: " + key)
    indexed = {case.idea_id: case for case in packet}
    expected = {(model, case.idea_id) for model in metadata["model_digests"] for case in packet}
    seen: set[tuple[str, str]] = set()
    rows = []
    projected = []
    for line in journal.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        projected.append({k: v for k, v in row.items() if k != "observations"})
        pair = (row["model"], row["idea_id"])
        if pair not in expected or pair in seen:
            raise ValueError("Unexpected or duplicate recorded model/case")
        seen.add(pair)
        case = indexed[row["idea_id"]]
        if case.reconciled is None:
            raise ValueError("Supplied reconciliation is required")
        saved = Verdict.model_validate(row["verdict"])
        value = VerdictInput(
            idea_id=case.idea_id,
            run_id=saved.run_id,
            version=saved.version,
            profile=case.profile,
            evidence=case.evidence,
            scores=saved.scores,
            facts=case.facts,
        )
        if Engine().evaluate(value).model_dump(mode="json") != saved.model_dump(mode="json"):
            raise ValueError("Frozen inputs do not reproduce the recorded baseline")
        rows.append(Observation(row["model"], value, case.reconciled))
    if seen != expected:
        raise ValueError("Every recorded model must cover every frozen case")
    snapshot_hash = hashlib.sha256(
        json.dumps(projected, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()
    if snapshot_hash != metadata.get("canonical_m11_snapshot_sha256"):
        raise ValueError("Recorded M11 snapshot projection differs")
    return rows


def candidates(baseline: EngineConfig) -> list[EngineConfig]:
    weights = [dict(v) for v in baseline.weights.values()]
    weights += [v[2] for v in weight_variants(baseline.weights[Goal.PORTFOLIO])]
    unique = {json.dumps({d.value: round(w[d], 12) for d in DIMENSIONS}, sort_keys=True): w for w in weights}
    result = []
    for go, no, floor, weight in itertools.product(
        (60, 65, 70, 75, 80), (40, 45, 50, 55, 60), (1.0, 1.5, 2.0), unique.values()
    ):
        data = baseline.model_dump(mode="json")
        data["thresholds"].update(T_go=go, T_no=no, floor=floor)
        data["weights"][Goal.PORTFOLIO.value] = {d.value: w for d, w in weight.items()}
        result.append(EngineConfig.model_validate(data))
    return result


def predictions(config: EngineConfig, rows: list[Observation]) -> dict[str, dict[str, Decision]]:
    result: dict[str, dict[str, Decision]] = {}
    engine = Engine(config)
    for row in rows:
        scores = {s.dimension: s.score for s in row.value.scores if s.score is not None}
        result.setdefault(row.model, {})[row.value.idea_id] = engine.decision(
            row.value, scores, config.weights[row.value.profile.goal]
        )
    return result


def search(
    rows: list[Observation], baseline: EngineConfig, options: list[EngineConfig]
) -> tuple[EngineConfig, list[dict[str, Any]]]:
    ranked = []
    seen: set[str] = set()
    for config in [baseline, *options]:
        if config.thresholds.confidence != baseline.thresholds.confidence:
            raise ValueError("The confidence/abstention gate is fixed")
        identity = json.dumps(config.model_dump(mode="json"), sort_keys=True)
        if identity in seen:
            continue
        seen.add(identity)
        values = predictions(config, rows)
        unsafe = sum(
            r.human == Decision.NO_GO and values[r.model][r.value.idea_id] == Decision.GO for r in rows
        )
        errors = sum(values[r.model][r.value.idea_id] != r.human for r in rows)
        distance = sum(
            abs(getattr(config.thresholds, key) - getattr(baseline.thresholds, key))
            for key in ("T_go", "T_no", "floor")
        )
        distance += sum(abs(config.weights[g][d] - baseline.weights[g][d]) for g in Goal for d in DIMENSIONS)
        ranked.append(((unsafe, errors, distance), config, values))
    selected = min(ranked, key=lambda item: item[0])[1]
    audit = [
        {
            "candidate": i,
            "unsafe_go": rank[0],
            "errors": rank[1],
            "distance": rank[2],
            "T_go": config.thresholds.T_go,
            "T_no": config.thresholds.T_no,
            "floor": config.thresholds.floor,
            "portfolio_weights": {d.value: w for d, w in config.weights[Goal.PORTFOLIO].items()},
            "predictions": {m: {k: v.value for k, v in p.items()} for m, p in values.items()},
        }
        for i, (rank, config, values) in enumerate(ranked)
    ]
    return selected, audit


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cases", type=Path, default=Path("eval/scoring/final-submitted-verdict-reviews.jsonl")
    )
    parser.add_argument(
        "--journal",
        type=Path,
        default=Path("docs/evidence/verdict-reviews/exploratory-20261205/outcomes.jsonl"),
    )
    parser.add_argument(
        "--provenance",
        type=Path,
        default=Path("docs/evidence/verdict-reviews/tuning-input-provenance.json"),
    )
    parser.add_argument("--reference", type=Path, default=Path("eval/scoring/verdict-review-cases.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Preserve earlier experiments; choose a new output directory")
    if subprocess.check_output(
        [
            "git",
            "status",
            "--porcelain",
            "--",
            "jobs",
            "services/verdict",
            "shared",
            "config",
            str(args.cases),
            str(args.journal),
            str(args.provenance),
            str(args.reference),
        ],
        text=True,
    ).strip():
        raise ValueError("Commit experiment source and frozen inputs before recording results")
    rows = load_observations(args.cases, args.journal, args.provenance, args.reference)
    baseline = load_config()
    selected, audit = search(rows, baseline, candidates(baseline))
    cases: list[VerdictCase] = list(read(args.cases))
    before = verdict_comparison(cases, predictions(baseline, rows))
    after = verdict_comparison(cases, predictions(selected, rows))
    constraints: dict[str, dict[str, int]] = {}
    for row in rows:
        counts = constraints.setdefault(
            row.model,
            {"hard_gate_blocked": 0, "missing_scores": 0, "low_confidence": 0, "threshold_eligible": 0},
        )
        scores = {s.dimension: s.score for s in row.value.scores if s.score is not None}
        if Engine(baseline).gates(row.value, scores)[1] is not None:
            counts["hard_gate_blocked"] += 1
        elif len(scores) != 6:
            counts["missing_scores"] += 1
        elif Engine(baseline).confidence(row.value) < baseline.thresholds.confidence:
            counts["low_confidence"] += 1
        else:
            counts["threshold_eligible"] += 1
    report = {
        "scope": "In-sample settings experiment; final supplied reviews have a declared rubric mismatch",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "experiment_sha256_lf": digest(Path(__file__), source=True),
        "cases": len(cases),
        "models": sorted({r.model for r in rows}),
        "candidate_count_including_baseline": len(audit),
        "distinct_prediction_patterns": len(
            {json.dumps(row["predictions"], sort_keys=True) for row in audit}
        ),
        "ranking": "Minimize human NO-GO predicted GO, then all errors, then distance from baseline",
        "parameter_grid": {
            "T_go": [60, 65, 70, 75, 80],
            "T_no": [40, 45, 50, 55, 60],
            "floor": [1, 1.5, 2],
            "confidence_fixed": baseline.thresholds.confidence,
            "weights": "Three goal presets plus twelve proportional portfolio perturbations",
        },
        "baseline_config": baseline.model_dump(mode="json"),
        "selected_config": selected.model_dump(mode="json"),
        "before": before,
        "after": after,
        "constraint_counts": constraints,
        "production_settings_change_justified": selected != baseline,
        "threshold_weight_search_performed": True,
        "official_rubric_aligned": False,
        "new_model_calls": 0,
        "new_hosted_calls": 0,
        "release_ready": False,
        "identities": {
            "cases_sha256": digest(args.cases),
            "journal_sha256": digest(args.journal),
            "config_sha256": digest(Path("config/verdict-v1.json")),
            "engine_sha256_lf": digest(Path("services/verdict/engine.py"), source=True),
        },
        "limitations": [
            "Small, in-sample selection set; no unseen generalization claim",
            "Supplied review criteria differ from official hard gates",
            "Frozen absent scores and gated cases cannot be repaired by threshold changes",
            "All labels, model scores, confidence gate and hard-gate implementation are unchanged",
        ],
    }
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.out / "candidates.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    with (args.out / "search.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["candidate", "unsafe_go", "errors", "distance", "T_go", "T_no", "floor"]
        )
        writer.writeheader()
        writer.writerows({k: row[k] for k in writer.fieldnames} for row in audit)
    print(
        json.dumps(
            {
                "candidate_count": len(audit),
                "settings_change_justified": selected != baseline,
                "before": before["versions"],
                "after": after["versions"],
            }
        )
    )


if __name__ == "__main__":
    main()
