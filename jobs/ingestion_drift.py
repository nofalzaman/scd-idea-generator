"""Reproducible corpus drift indicators, not market-growth or model-quality claims."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import Field

from shared.contracts import Contract, Decision, IdeaCard


class DriftPolicy(Contract):
    version: str = "ingestion-drift@v1"
    max_fetch_age_days: int = Field(default=14, ge=1)
    source_total_variation: float = Field(default=0.15, ge=0, le=1, allow_inf_nan=False)
    niche_total_variation: float = Field(default=0.20, ge=0, le=1, allow_inf_nan=False)
    stale_share_increase: float = Field(default=0.10, ge=0, le=1, allow_inf_nan=False)
    removed_card_share: float = Field(default=0.10, ge=0, le=1, allow_inf_nan=False)
    verdict_total_variation: float = Field(default=0.15, ge=0, le=1, allow_inf_nan=False)


def aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Drift timestamps must include a timezone")


def validate(cards: list[IdeaCard], as_of: datetime) -> None:
    if len({card.id for card in cards}) != len(cards):
        raise ValueError("Duplicate card IDs cannot establish drift")
    for card in cards:
        if card.synthetic:
            raise ValueError("Synthetic cards cannot establish real ingestion drift")
        aware(card.fetched_at)
        if card.fetched_at > as_of:
            raise ValueError("Fetched timestamp is later than the report time")
        if card.published_at is not None:
            aware(card.published_at)
            if card.published_at > as_of:
                raise ValueError("Published timestamp is later than the report time")


def distribution(cards: list[IdeaCard], niche: bool = False) -> dict[str, float]:
    counts: dict[str, float] = {}
    for card in cards:
        labels = sorted(set(card.niche_tags)) if niche else [card.source]
        labels = labels or ["unclassified"]
        for label in labels:
            counts[label] = counts.get(label, 0.0) + 1 / len(labels)
    return {label: counts[label] / len(cards) for label in sorted(counts)}


def variation(left: dict[str, float], right: dict[str, float]) -> float:
    if not right:
        return 1.0 if left else 0.0
    return sum(abs(left.get(key, 0) - right.get(key, 0)) for key in left.keys() | right.keys()) / 2


def content(card: IdeaCard) -> str:
    return json.dumps(card.model_dump(mode="json", exclude={"fetched_at"}), sort_keys=True)


def summarize(cards: list[IdeaCard], as_of: datetime, policy: DriftPolicy) -> dict[str, Any]:
    stale = sum(card.fetched_at < as_of - timedelta(days=policy.max_fetch_age_days) for card in cards)
    return {
        "cards": len(cards),
        "sources": dict(sorted(Counter(card.source for card in cards).items())),
        "source_distribution": distribution(cards),
        "niche_distribution": distribution(cards, niche=True),
        "stale_fetch_count": stale,
        "stale_fetch_share": stale / len(cards) if cards else None,
        "unknown_published_at": sum(card.published_at is None for card in cards),
        "missing_problem": sum(
            not card.problem.strip() or card.problem.startswith("Not explicitly") for card in cards
        ),
        "missing_customer": sum(
            not card.customer.strip() or card.customer.startswith("Not explicitly") for card in cards
        ),
    }


def compare(
    baseline: list[IdeaCard], candidate: list[IdeaCard], as_of: datetime, policy: DriftPolicy | None = None
) -> dict[str, Any]:
    policy = policy or DriftPolicy()
    aware(as_of)
    validate(baseline, as_of)
    validate(candidate, as_of)
    if not baseline:
        raise ValueError("A nonempty baseline is required")
    before, after = summarize(baseline, as_of, policy), summarize(candidate, as_of, policy)
    old, new = {c.id: c for c in baseline}, {c.id: c for c in candidate}
    added, removed = sorted(new.keys() - old.keys()), sorted(old.keys() - new.keys())
    changed = sorted(key for key in old.keys() & new.keys() if content(old[key]) != content(new[key]))
    source_tv = variation(before["source_distribution"], after["source_distribution"])
    niche_tv = variation(before["niche_distribution"], after["niche_distribution"])
    stale_delta = after["stale_fetch_share"] - before["stale_fetch_share"] if candidate else None
    observed = {
        "source_total_variation": source_tv,
        "niche_total_variation": niche_tv,
        "stale_share_increase": stale_delta,
        "removed_card_share": len(removed) / len(baseline),
    }
    thresholds = policy.model_dump()
    alerts = [key for key, value in observed.items() if value is not None and value > thresholds[key]]
    if not candidate:
        alerts.append("empty_candidate")
    return {
        "policy": thresholds,
        "as_of": as_of.isoformat(),
        "baseline": before,
        "candidate": after,
        "changes": {"added_ids": added, "removed_ids": removed, "content_changed_ids": changed},
        "observed": observed,
        "alerts": alerts,
        "pass": not alerts,
        "scope": "Source-snapshot drift indicators only; not retrieval accuracy or market trends. "
        "Freshness measures fetch age, not publication age. Niche tags have equal per-card weight.",
    }


def persist_report(
    candidate: list[IdeaCard],
    baseline_path: Path,
    policy_path: Path,
    output_dir: Path,
    as_of: datetime,
    candidate_sha256: str,
) -> dict[str, Any]:
    baseline_raw = baseline_path.read_bytes()
    baseline = [
        IdeaCard.model_validate_json(line)
        for line in baseline_raw.decode("utf-8").splitlines()
        if line.strip()
    ]
    policy = DriftPolicy.model_validate_json(policy_path.read_text(encoding="utf-8"))
    report = compare(baseline, candidate, as_of, policy)
    report["input_sha256"] = {
        "baseline": hashlib.sha256(baseline_raw).hexdigest(),
        "candidate": candidate_sha256,
    }
    report["verdict_distribution"] = {
        "status": "not_measured",
        "reason": "Paired fixed-case verdict outputs not supplied",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    name = as_of.strftime("%Y%m%dT%H%M%S%f") + ".json"
    destination = output_dir / name
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return {
        "pass": report["pass"],
        "alerts": report["alerts"],
        "observed": report["observed"],
        "baseline_cards": len(baseline),
        "candidate_cards": len(candidate),
        "report_file": name,
        "verdict_distribution": "not_measured",
    }


def verdict_shift(baseline: dict[str, str], candidate: dict[str, str], policy: DriftPolicy) -> dict[str, Any]:
    if not baseline or baseline.keys() != candidate.keys():
        raise ValueError("Verdict drift requires the same nonempty fixed case IDs")
    old = {key: Decision(value).value for key, value in baseline.items()}
    new = {key: Decision(value).value for key, value in candidate.items()}
    counts_before, counts_after = Counter(old.values()), Counter(new.values())
    before = {decision.value: counts_before[decision.value] / len(old) for decision in Decision}
    after = {decision.value: counts_after[decision.value] / len(new) for decision in Decision}
    distance = variation(before, after)
    return {
        "status": "measured",
        "cases": len(old),
        "baseline_counts": {decision.value: counts_before[decision.value] for decision in Decision},
        "candidate_counts": {decision.value: counts_after[decision.value] for decision in Decision},
        "total_variation": distance,
        "changed_case_ids": sorted(key for key in old if old[key] != new[key]),
        "alert": distance > policy.verdict_total_variation,
        "scope": "Fixed-case verdict distribution shift; this is not agreement with human labels.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    parser.add_argument("--policy", type=Path, default=Path("config/ingestion-drift-v1.json"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline-verdicts", type=Path)
    parser.add_argument("--candidate-verdicts", type=Path)
    args = parser.parse_args()
    policy = DriftPolicy.model_validate_json(args.policy.read_text(encoding="utf-8"))
    inputs = {
        name: path.read_bytes() for name, path in (("baseline", args.baseline), ("candidate", args.candidate))
    }
    rows = {
        name: [
            IdeaCard.model_validate_json(line) for line in raw.decode("utf-8").splitlines() if line.strip()
        ]
        for name, raw in inputs.items()
    }
    report = compare(rows["baseline"], rows["candidate"], args.as_of, policy)
    if bool(args.baseline_verdicts) != bool(args.candidate_verdicts):
        raise ValueError("Supply both fixed-case verdict files or neither")
    report["verdict_distribution"] = {
        "status": "not_measured",
        "reason": "Paired fixed-case verdict outputs not supplied",
    }
    if args.baseline_verdicts:
        verdict_inputs = {
            name: path.read_bytes()
            for name, path in (("baseline", args.baseline_verdicts), ("candidate", args.candidate_verdicts))
        }
        shift = verdict_shift(
            json.loads(verdict_inputs["baseline"]), json.loads(verdict_inputs["candidate"]), policy
        )
        shift["input_sha256"] = {
            name: hashlib.sha256(raw).hexdigest() for name, raw in verdict_inputs.items()
        }
        report["verdict_distribution"] = shift
        if shift["alert"]:
            report["alerts"].append("verdict_total_variation")
            report["pass"] = False
    report["input_sha256"] = {name: hashlib.sha256(raw).hexdigest() for name, raw in inputs.items()}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "alerts": report["alerts"], "out": str(args.out)}))
    if not report["pass"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
