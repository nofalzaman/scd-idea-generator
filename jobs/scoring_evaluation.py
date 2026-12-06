"""Offline, provider-neutral Phase 4 evaluation. Never infer human review or missing predictions."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from services.kb.index import chunks
from shared.contracts import (
    Contract,
    Decision,
    Dimension,
    DimensionScore,
    Evidence,
    IdeaCard,
    IdeaInput,
    Profile,
)

Finite = Annotated[float, Field(ge=0, allow_inf_nan=False)]


def strict_json(raw: str) -> Any:
    def constant(value: str) -> None:
        raise ValueError(f"Non-JSON constant: {value}")

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    return json.loads(raw, parse_constant=constant, object_pairs_hook=pairs)


class HumanScore(Contract):
    reviewer: Literal["Aoun", "Nofal"]
    score: Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)] | None
    evidence_ids: list[str]
    reason: Annotated[str, Field(min_length=10)]


class DraftScore(Contract):
    """A provider-produced draft is not a human check."""

    provider_model: str = Field(min_length=1)
    score: Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)] | None
    evidence_ids: list[str]
    reason: Annotated[str, Field(min_length=10)]


class Example(Contract):
    example_id: str = Field(min_length=1)
    idea_id: str = Field(min_length=1)
    idea: IdeaInput
    profile: Profile
    dimension: Dimension
    rubric_version: str
    evidence: list[Evidence] = Field(min_length=1)
    origin: Literal["ai_draft", "student_authored"]
    draft: DraftScore | None = None
    human: HumanScore | None = None

    @model_validator(mode="after")
    def attribution(self) -> "Example":
        ids = [e.evidence_id for e in self.evidence]
        if len(ids) != len(set(ids)) or any(e.synthetic for e in self.evidence):
            raise ValueError("Examples require distinct real corpus citations")
        if self.rubric_version != f"{self.dimension.value}@v1":
            raise ValueError("Unregistered rubric")
        for label in (self.draft, self.human):
            if label is None:
                continue
            cited = label.evidence_ids
            if len(cited) != len(set(cited)) or not set(cited) <= set(ids):
                raise ValueError("Human review must cite known IDs without duplicates")
            if label.score is not None and not cited:
                raise ValueError("Numeric human labels need evidence")
        return self


class VerdictCase(Contract):
    """Reserved independently of training, even before students finish labelling."""

    idea_id: str
    idea: IdeaInput
    aoun: Decision | None = None
    nofal: Decision | None = None
    reconciled: Decision | None = None
    reconciliation: str = ""

    @model_validator(mode="after")
    def reconciliation_is_explicit(self) -> "VerdictCase":
        if self.reconciled is not None:
            if self.aoun is None or self.nofal is None:
                raise ValueError("Two independent labels are required before reconciliation")
            if self.aoun != self.nofal and len(self.reconciliation.strip()) < 10:
                raise ValueError("Disagreements require a reconciliation explanation")
        return self


class Prediction(Contract):
    example_id: str
    model: str = Field(min_length=1)
    raw_output: str
    latency_ms: Finite
    cost_usd: Finite | None = None
    error: str | None = None


def fingerprint(idea: IdeaInput) -> str:
    # Wording aliases with different IDs must not cross the train/test boundary.
    text = " ".join(idea.text.casefold().split())
    return hashlib.sha256(text.encode()).hexdigest()


def partition(
    rows: list[Example], reserved: list[VerdictCase], test_fraction: float = 0.2, seed: str = "scoring@v1"
) -> tuple[list[Example], list[Example]]:
    if not 0 < test_fraction < 1:
        raise ValueError("Test fraction must be between zero and one")
    if len({r.example_id for r in rows}) != len(rows):
        raise ValueError("Duplicate example IDs")
    blocked_ids = {r.idea_id for r in reserved}
    blocked_text = {fingerprint(r.idea) for r in reserved}
    by_id: dict[str, str] = {}
    for row in rows:
        key = fingerprint(row.idea)
        if row.idea_id in blocked_ids or key in blocked_text:
            raise ValueError("Verdict evaluation ideas cannot enter the scoring dataset")
        if row.idea_id in by_id and by_id[row.idea_id] != key:
            raise ValueError("One idea ID cannot identify different idea texts")
        by_id[row.idea_id] = key
    groups = sorted(set(by_id.values()), key=lambda k: hashlib.sha256(f"{seed}:{k}".encode()).hexdigest())
    if len(groups) < 2:
        raise ValueError("At least two distinct ideas are required")
    n_test = max(1, min(len(groups) - 1, round(len(groups) * test_fraction)))
    held_out = set(groups[:n_test])
    return (
        [r for r in rows if fingerprint(r.idea) not in held_out],
        [r for r in rows if fingerprint(r.idea) in held_out],
    )


def readiness(train: list[Example], test: list[Example]) -> dict[str, Any]:
    """Count reviewed examples, not unlabelled scaffolding, toward acceptance."""
    labelled = [r for r in train + test if r.human is not None or r.draft is not None]
    levels = {
        d.value: sorted(
            {
                label.score
                for r in labelled
                if r.dimension == d and (label := r.human or r.draft) and label.score is not None
            }
        )
        for d in Dimension
    }
    needs = []
    if len(train) < 300 or any(r.human is None and r.draft is None for r in train):
        needs.append("FILL: at least 300 labelled training examples; unlabelled rows do not count")
    if sum(r.human is not None for r in test) < 60:
        needs.append("FILL: at least 60 human-checked held-out examples")
    if any(not set(range(6)) <= set(values) for values in levels.values()):
        needs.append("FILL: rubric-justified coverage of scores 0 through 5 in every dimension")
    return {
        "train_rows": len(train),
        "test_rows": len(test),
        "labelled_rows": len(labelled),
        "human_checked": sum(r.human is not None for r in train + test),
        "score_levels": levels,
        "ready": not needs,
        "needs_human": needs,
    }


def compare_scores(
    examples: list[Example], predictions: list[Prediction], models: list[str]
) -> dict[str, Any]:
    if not examples or any(r.human is None for r in examples):
        raise ValueError("FILL: model comparison requires a nonempty fully human-checked held-out set")
    if len({r.example_id for r in examples}) != len(examples):
        raise ValueError("Duplicate held-out example IDs")
    if not models or len(models) != len(set(models)):
        raise ValueError("Declare distinct model identities")
    known = {r.example_id for r in examples}
    indexed: dict[tuple[str, str], Prediction] = {}
    for prediction in predictions:
        key = (prediction.model, prediction.example_id)
        if key in indexed or prediction.example_id not in known or prediction.model not in models:
            raise ValueError("Duplicate, unknown or undeclared model prediction")
        indexed[key] = prediction
    reports = {}
    for model in models:
        valid_json = valid_schema = valid_evidence = within = absent = abstained = correct_abstentions = 0
        cited_real = cited_total = 0
        numeric = human_abstentions = 0
        errors: list[float] = []
        latency: list[float] = []
        cost = 0.0
        cost_measurements = 0
        for row in examples:
            assert row.human is not None
            target = row.human.score
            numeric += target is not None
            human_abstentions += target is None
            p = indexed.get((model, row.example_id))
            if p is None:
                absent += 1
                continue
            latency.append(p.latency_ms)
            if p.cost_usd is not None:
                cost += p.cost_usd
                cost_measurements += 1
            if p.error:
                continue
            try:
                raw = strict_json(p.raw_output)
            except (ValueError, TypeError):
                continue
            valid_json += 1
            try:
                score = DimensionScore.model_validate(raw)
            except ValueError:
                continue
            if (
                score.dimension != row.dimension
                or score.rubric_version != row.rubric_version
                or score.model != model
            ):
                continue
            valid_schema += 1
            actual_ids = set(score.evidence_ids)
            supplied = {e.evidence_id for e in row.evidence}
            cited_total += len(actual_ids)
            cited_real += len(actual_ids & supplied)
            if not actual_ids <= supplied:
                continue
            valid_evidence += 1
            if score.score is None:
                abstained += 1
                correct_abstentions += target is None
            elif target is not None:
                error = abs(score.score - target)
                errors.append(error)
                within += error <= 1
        total = len(examples)
        reports[model] = {
            "expected": total,
            "missing": absent,
            "valid_json_rate": valid_json / total,
            "valid_schema_rate": valid_schema / total,
            "valid_evidence_response_rate": valid_evidence / total,
            "real_evidence_id_share": cited_real / cited_total if cited_total else None,
            "numeric_human_labels": numeric,
            "scored_numeric_pairs": len(errors),
            "numeric_coverage": len(errors) / numeric if numeric else None,
            "mae_on_valid_numeric_pairs": sum(errors) / len(errors) if errors else None,
            "within_one_all_numeric_labels": within / numeric if numeric else None,
            "abstentions": abstained,
            "human_abstentions": human_abstentions,
            "correct_abstention_rate": correct_abstentions / human_abstentions if human_abstentions else None,
            "mean_latency_ms_observed": sum(latency) / len(latency) if latency else None,
            "total_cost_usd_observed": cost if cost_measurements else None,
            "cost_measurements": cost_measurements,
            "cost_per_expected_score_usd": cost / total if cost_measurements == total else None,
            "complete": absent == 0,
        }
    return {
        "scope": "Human-checked held-out examples only; absent/invalid outputs remain in rate denominators",
        "models": reports,
    }


def verdict_comparison(
    cases: list[VerdictCase], predictions: dict[str, dict[str, Decision]]
) -> dict[str, Any]:
    if not cases or any(c.reconciled is None for c in cases):
        raise ValueError("FILL: independently labelled and reconciled verdict cases required")
    ids = {c.idea_id for c in cases}
    if len(ids) != len(cases) or len({fingerprint(c.idea) for c in cases}) != len(cases):
        raise ValueError("Duplicate verdict case IDs")
    if not predictions:
        raise ValueError("At least one actual verdict prediction version is required")
    result = {}
    for version, outcomes in predictions.items():
        if set(outcomes) != ids:
            raise ValueError("Every compared version must predict the exact same verdict cases")
        matrix = {d.value: {p.value: 0 for p in Decision} for d in Decision}
        for c in cases:
            assert c.reconciled is not None
            matrix[c.reconciled.value][outcomes[c.idea_id].value] += 1
        result[version] = {
            "confusion_matrix_actual_rows_predicted_columns": matrix,
            "agreement": sum(outcomes[c.idea_id] == c.reconciled for c in cases) / len(cases),
            "human_no_go_predicted_go": matrix[Decision.NO_GO][Decision.GO],
        }
    labels = Counter((c.aoun, c.nofal) for c in cases)
    return {
        "cases": len(cases),
        "independent_agreement": sum(n for (a, b), n in labels.items() if a == b) / len(cases),
        "versions": result,
    }


def read_examples(path: Path) -> list[Example]:
    return [
        Example.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def verify_held_out(rows: list[Example], train: list[Example], test: list[Example]) -> None:
    """Freeze test inputs while allowing genuine later human labels to be added."""
    train_ids = {r.idea_id for r in train}
    train_text = {fingerprint(r.idea) for r in train}
    test_rows = {r.example_id: r for r in test}
    for row in rows:
        if row.idea_id in train_ids or fingerprint(row.idea) in train_text:
            raise ValueError("Training ideas cannot be evaluated as held-out")
        saved = test_rows.get(row.example_id)
        exclude = {"human", "draft"}
        if saved is None or saved.model_dump(exclude=exclude) != row.model_dump(exclude=exclude):
            raise ValueError("Evaluation inputs must match the frozen test split")


def verify_corpus(rows: list[Example], cards: list[IdeaCard]) -> None:
    """Supplied IDs alone do not prove that a citation exists in the corpus."""
    by_id = {c.id: c for c in cards}
    if len(by_id) != len(cards):
        raise ValueError("Duplicate corpus card IDs")
    for row in rows:
        for evidence in row.evidence:
            card = by_id.get(evidence.card_id)
            if card is None or card.synthetic:
                raise ValueError("Evidence card is absent from the real corpus snapshot")
            known = {f"{card.id}#{hashlib.sha256(q.encode()).hexdigest()[:16]}": q for q in chunks(card.text)}
            if (
                known.get(evidence.evidence_id) != evidence.quote
                or evidence.url != card.url
                or evidence.source != card.source
                or evidence.independent_source != card.independent_source
            ):
                raise ValueError("Evidence ID, excerpt or attribution differs from the corpus snapshot")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    split = sub.add_parser("split")
    split.add_argument("--examples", type=Path, required=True)
    split.add_argument("--reserved-verdicts", type=Path, required=True)
    split.add_argument("--out", type=Path, required=True)
    split.add_argument("--corpus", type=Path, default=Path("data/snapshots/public-cards.jsonl"))
    score = sub.add_parser("compare")
    score.add_argument("--examples", type=Path, required=True)
    score.add_argument("--predictions", type=Path, required=True)
    score.add_argument("--models", nargs="+", required=True)
    score.add_argument("--split", type=Path, required=True)
    score.add_argument("--corpus", type=Path, default=Path("data/snapshots/public-cards.jsonl"))
    score.add_argument("--out", type=Path, required=True)
    verdict = sub.add_parser("verdicts")
    verdict.add_argument("--cases", type=Path, required=True)
    verdict.add_argument("--predictions", type=Path, required=True)
    verdict.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "verdicts":
        cases = [
            VerdictCase.model_validate_json(line)
            for line in args.cases.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        raw = strict_json(args.predictions.read_text(encoding="utf-8"))
        outcomes = {
            version: {key: Decision(value) for key, value in predictions.items()}
            for version, predictions in raw.items()
        }
        report = verdict_comparison(cases, outcomes)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return
    rows = read_examples(args.examples)
    corpus_bytes = args.corpus.read_bytes()
    cards = [
        IdeaCard.model_validate_json(line)
        for line in corpus_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(rows, cards)
    corpus_sha = hashlib.sha256(corpus_bytes).hexdigest()
    if args.command == "split":
        reserved = [
            VerdictCase.model_validate_json(line)
            for line in args.reserved_verdicts.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if not reserved:
            raise ValueError("Reserve the separate verdict evaluation ideas before splitting")
        train, test = partition(rows, reserved)
        args.out.mkdir(parents=True, exist_ok=False)
        for name, subset in (("train", train), ("test", test)):
            (args.out / f"{name}.jsonl").write_text(
                "".join(r.model_dump_json() + "\n" for r in subset), encoding="utf-8"
            )
        (args.out / "manifest.json").write_text(
            json.dumps(
                {
                    "seed": "scoring@v1",
                    "test_fraction": 0.2,
                    "examples_sha256": hashlib.sha256(args.examples.read_bytes()).hexdigest(),
                    "reserved_sha256": hashlib.sha256(args.reserved_verdicts.read_bytes()).hexdigest(),
                    "corpus_sha256": corpus_sha,
                    "train_sha256": hashlib.sha256((args.out / "train.jsonl").read_bytes()).hexdigest(),
                    "test_sha256": hashlib.sha256((args.out / "test.jsonl").read_bytes()).hexdigest(),
                    "train_example_ids": [r.example_id for r in train],
                    "test_example_ids": [r.example_id for r in test],
                },
                indent=2,
            )
        )
        report = readiness(train, test)
        (args.out / "readiness.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    else:
        manifest = strict_json((args.split / "manifest.json").read_text(encoding="utf-8"))
        if manifest["corpus_sha256"] != corpus_sha:
            raise ValueError("Comparison must use the same frozen corpus snapshot as the split")
        for name in ("train", "test"):
            digest = hashlib.sha256((args.split / f"{name}.jsonl").read_bytes()).hexdigest()
            if digest != manifest[f"{name}_sha256"]:
                raise ValueError(
                    "Frozen split files changed; add human reviews in a separate evaluation file"
                )
        verify_held_out(
            rows, read_examples(args.split / "train.jsonl"), read_examples(args.split / "test.jsonl")
        )
        predictions = [
            Prediction.model_validate_json(line)
            for line in args.predictions.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        report = compare_scores(rows, predictions, args.models)
        report["examples_sha256"] = hashlib.sha256(args.examples.read_bytes()).hexdigest()
        report["predictions_sha256"] = hashlib.sha256(args.predictions.read_bytes()).hexdigest()
        report["corpus_sha256"] = corpus_sha
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
