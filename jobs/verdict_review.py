"""Separate, unlabelled whole-idea cases. Human decisions are never generated."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import model_validator

from jobs.scoring_evaluation import Example, VerdictCase, fingerprint, read_examples, verify_corpus
from services.kb.index import chunks
from shared.contracts import Decision, Dimension, Evidence, GateFacts, Goal, IdeaCard, IdeaInput, Profile
from shared.text import tokens


class ReviewCase(VerdictCase):
    profile: Profile
    evidence: list[Evidence]
    facts: GateFacts
    origin: Literal["ai_draft"] = "ai_draft"
    aoun_reason: str = ""
    nofal_reason: str = ""

    @model_validator(mode="after")
    def contextual_labels(self) -> "ReviewCase":
        ids = [e.evidence_id for e in self.evidence]
        if len(ids) != len(set(ids)) or any(e.synthetic for e in self.evidence):
            raise ValueError("Distinct real evidence required")
        for person in ("aoun", "nofal"):
            if getattr(self, person) is not None and len(getattr(self, person + "_reason").strip()) < 10:
                raise ValueError("Every human verdict needs its own explanation")
        if self.reconciled is not None and len(self.reconciliation.strip()) < 10:
            raise ValueError("Every reconciled verdict needs an explicit reason")
        return self


def context(row: ReviewCase) -> dict[str, Any]:
    return row.model_dump(
        mode="json", exclude={"aoun", "nofal", "reconciled", "reconciliation", "aoun_reason", "nofal_reason"}
    )


def prepare(cards: list[IdeaCard], scoring: list[Example]) -> list[ReviewCase]:
    excluded = {row.evidence[0].card_id for row in scoring if row.evidence}
    chosen = []
    for source, count in (("github", 6), ("hackernews", 4), ("ycombinator", 2)):
        pool = sorted(
            (c for c in cards if c.source == source and c.id not in excluded),
            key=lambda c: hashlib.sha256(("verdict-review@v1:" + c.id).encode()).hexdigest(),
        )
        if len(pool) < count:
            raise ValueError("Not enough unreserved public cards")
        chosen.extend(pool[:count])
    terms = {c.id: set(tokens(c.name + " " + c.summary)) for c in cards}
    result = []
    for index, anchor in enumerate(chosen):
        nearby = sorted(
            (c for c in cards if c.id != anchor.id),
            key=lambda c: (-len(terms[anchor.id] & terms[c.id]), c.id),
        )
        selected = [anchor]
        for c in nearby:
            if len(selected) >= 4:
                break
            if terms[anchor.id] & terms[c.id] and c.independent_source not in {
                v.independent_source for v in selected
            }:
                selected.append(c)
        evidence = []
        for card in selected:
            quote = chunks(card.text)[0]
            evidence.append(
                Evidence(
                    evidence_id=card.id + "#" + hashlib.sha256(quote.encode()).hexdigest()[:16],
                    card_id=card.id,
                    quote=quote,
                    source=card.source,
                    url=card.url,
                    retrieved_at=card.fetched_at,
                    independent_source=card.independent_source,
                )
            )
        effort = [20, 80, 300, 1000][index % 4]
        idea = IdeaInput(
            title=f"{anchor.name[:120]}: independent review concept",
            text=f"Create a student-maintained evidence comparison notebook about {anchor.name}. "
            f"Public context: {anchor.summary[:600]}. "
            "The proposed notebook compares documented capabilities and missing information. "
            "This AI-authored project hypothesis and effort estimate do not establish customer demand.",
            niche=anchor.niche_tags[0] if anchor.niche_tags else "general",
            target_customer="Student teams exploring the cited topic",
            estimated_hours=effort,
        )
        if fingerprint(idea) in {fingerprint(r.idea) for r in scoring}:
            raise ValueError("Scoring idea leaked into verdict cases")
        result.append(
            ReviewCase(
                idea_id=f"VR{index + 1:02d}",
                idea=idea,
                profile=Profile(
                    user_id="verdict-review",
                    skills=["python", "typescript"],
                    hours_per_week=10,
                    weeks_available=12,
                    team_size=2,
                    compute="laptop",
                    goal=Goal.PORTFOLIO,
                    interests=["developer tools"],
                ),
                evidence=evidence,
                facts=GateFacts(estimated_hours=effort),
            )
        )
    verify_corpus(
        [
            Example(
                example_id=r.idea_id,
                idea_id=r.idea_id,
                idea=r.idea,
                profile=r.profile,
                dimension=Dimension("demand_pain"),
                rubric_version="demand_pain@v1",
                evidence=r.evidence,
                origin="ai_draft",
            )
            for r in result
        ],
        cards,
    )
    return result


def read(path: Path) -> list[ReviewCase]:
    return [
        ReviewCase.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def combine(original: list[ReviewCase], aoun: list[ReviewCase], nofal: list[ReviewCase]) -> list[ReviewCase]:
    expected = {r.idea_id: r for r in original}
    if len(expected) != len(original):
        raise ValueError("Duplicate original cases")
    for packet in (aoun, nofal):
        if len(packet) != len(expected) or {r.idea_id for r in packet} != set(expected):
            raise ValueError("Missing, duplicate or unknown cases")
    indexed = [{r.idea_id: r for r in packet} for packet in (aoun, nofal)]
    result = []
    for key, base in expected.items():
        changes: dict[str, Any] = {}
        for person, by_id in zip(("aoun", "nofal"), indexed, strict=True):
            row = by_id[key]
            if context(row) != context(base):
                raise ValueError("Review changed frozen idea/profile/evidence")
            other = "nofal" if person == "aoun" else "aoun"
            if (
                getattr(row, other) is not None
                or getattr(row, other + "_reason")
                or row.reconciled is not None
                or row.reconciliation
            ):
                raise ValueError("Independent packet must contain only its own decision")
            if getattr(row, person) is None:
                raise ValueError("Missing human decision")
            changes[person] = getattr(row, person)
            changes[person + "_reason"] = getattr(row, person + "_reason")
        result.append(ReviewCase.model_validate({**base.model_dump(), **changes}))
    return result


def validate_frozen(original: list[ReviewCase], reviewed: list[ReviewCase]) -> None:
    expected = {r.idea_id: r for r in original}
    if not expected or len(expected) != len(original):
        raise ValueError("Frozen reference must contain distinct cases")
    if len(reviewed) != len(expected) or {r.idea_id for r in reviewed} != set(expected):
        raise ValueError("Missing, duplicate or unknown reviewed cases")
    for row in reviewed:
        if context(row) != context(expected[row.idea_id]):
            raise ValueError("Reconciled review changed frozen idea/profile/facts/evidence")


def review_summary(rows: list[ReviewCase]) -> dict[str, Any]:
    counts = {decision.value: sum(r.reconciled == decision for r in rows) for decision in Decision}
    return {
        "cases": len(rows),
        "aoun_labels": sum(r.aoun is not None for r in rows),
        "nofal_labels": sum(r.nofal is not None for r in rows),
        "reconciled": sum(r.reconciled is not None for r in rows),
        "ready": bool(rows) and all(r.reconciled is not None for r in rows),
        "reconciled_class_counts": counts,
        "missing_verdict_classes": [name for name, count in counts.items() if count == 0],
        "class_coverage_complete": all(counts.values()),
        "scope": "Review completeness and class coverage; not a scoring-quality or release pass",
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["prepare", "combine", "validate"])
    p.add_argument("--out", type=Path)
    p.add_argument("--original", type=Path, default=Path("eval/scoring/verdict-review-cases.jsonl"))
    p.add_argument("--reference", type=Path, default=Path("eval/scoring/verdict-review-cases.jsonl"))
    p.add_argument("--aoun", type=Path)
    p.add_argument("--nofal", type=Path)
    args = p.parse_args()
    if args.action == "prepare":
        cards = [
            IdeaCard.model_validate_json(s)
            for s in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
            if s.strip()
        ]
        result = prepare(
            cards,
            read_examples(Path("eval/scoring/human-held-out.jsonl"))
            + read_examples(Path("eval/scoring/training-candidates.jsonl")),
        )
    elif args.action == "combine":
        if args.aoun is None or args.nofal is None:
            p.error("Both independently completed packets required")
        result = combine(read(args.original), read(args.aoun), read(args.nofal))
    else:
        result = read(args.original)
        validate_frozen(read(args.reference), result)
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write("".join(r.model_dump_json() + "\n" for r in result))
    summary = review_summary(result)
    print(json.dumps(summary))
    if args.action == "validate" and not summary["ready"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
