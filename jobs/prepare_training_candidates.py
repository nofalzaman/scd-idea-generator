"""Deterministic AI-authored hypotheses with real citations; no labels are invented."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from jobs.prepare_scoring_data import check_separation
from jobs.scoring_evaluation import Example, read_examples, verify_corpus
from services.kb.index import chunks
from shared.contracts import Dimension, Evidence, Goal, IdeaCard, IdeaInput, Profile
from shared.text import tokens

VERSION = "training-candidates@v1"
PATTERNS = (
    "a local reproducibility checklist and results viewer",
    "a small compatibility smoke-test harness",
    "a read-only comparison report for two saved versions",
    "a searchable onboarding exercise gallery",
    "a local metadata quality checker",
    "a classroom demonstration with repeatable test cases",
    "an accessibility review checklist and sample report",
    "a scoped export-format validator",
)
QUOTAS = {"github": 30, "hackernews": 10, "ycombinator": 10}


def prepare(cards: list[IdeaCard], held_out: list[Example]) -> list[Example]:
    if not held_out:
        raise ValueError("Explicit held-out reservations are required")
    if len({c.id for c in cards}) != len(cards) or any(c.synthetic for c in cards):
        raise ValueError("Distinct real corpus cards are required")
    verify_corpus(held_out, cards)
    reserved_cards = {e.card_id for row in held_out for e in row.evidence}
    chosen = []
    for source, count in QUOTAS.items():
        pool = sorted(
            (c for c in cards if c.source == source and c.id not in reserved_cards),
            key=lambda c: hashlib.sha256((VERSION + c.id).encode()).hexdigest(),
        )
        if len(pool) < count:
            raise ValueError("Insufficient unreserved source cards for the declared quotas")
        chosen.extend(pool[:count])
    card_terms = {c.id: set(tokens(c.name + " " + c.summary)) for c in cards}
    rows = []
    for index, anchor in enumerate(chosen):
        identifier = f"TR{index + 1:03d}"
        hours = [10, 40, 100, 300, 1000][index % 5]
        idea = IdeaInput(
            title=f"{anchor.name[:120]}: student prototype",
            text=f"Build {PATTERNS[index % len(PATTERNS)]} around one documented capability or topic of "
            f"{anchor.name}. Source context: {anchor.summary[:700]}. "
            "This is an AI-authored project hypothesis; scope, effort and target users are proposed, "
            "not observed customer demand. Do not claim unreported source capabilities.",
            target_customer="Student teams evaluating the cited tool or topic",
            niche=anchor.niche_tags[0] if anchor.niche_tags else "general",
            estimated_hours=hours,
        )
        profile = Profile(
            user_id="training-proposal",
            skills=["python", "typescript"],
            hours_per_week=[5, 10, 15][index % 3],
            weeks_available=[4, 8, 12][index % 3],
            team_size=1 + index % 2,
            compute="laptop",
            goal=[Goal.PORTFOLIO, Goal.COURSE, Goal.STARTUP][index % 3],
            interests=["developer tools"],
        )
        terms = card_terms[anchor.id]
        nearby = sorted(
            (c for c in cards if c.id != anchor.id),
            key=lambda c: (-len(terms & card_terms[c.id]) / max(1, len(card_terms[c.id])) ** 0.5, c.id),
        )
        selected = [anchor]
        for card in nearby:
            if len(selected) == 3:
                break
            if terms & card_terms[card.id] and card.independent_source not in {
                c.independent_source for c in selected
            }:
                selected.append(card)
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
        for dimension in Dimension:
            rows.append(
                Example(
                    example_id=identifier + "-" + dimension.value,
                    idea_id=identifier,
                    idea=idea,
                    profile=profile,
                    dimension=dimension,
                    rubric_version=dimension.value + "@v1",
                    evidence=evidence,
                    origin="ai_draft",
                    draft=None,
                    human=None,
                )
            )
    check_separation(rows, held_out)
    verify_corpus(rows, cards)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, default=Path("data/snapshots/public-cards.jsonl"))
    parser.add_argument("--held-out", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cards = [
        IdeaCard.model_validate_json(line)
        for line in args.corpus.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = prepare(cards, read_examples(args.held_out))
    args.out.mkdir(parents=True, exist_ok=False)
    output = args.out / "candidates.jsonl"
    output.write_text("".join(row.model_dump_json() + "\n" for row in rows), encoding="utf-8", newline="\n")
    report = {
        "generator_version": VERSION,
        "ideas": len({r.idea_id for r in rows}),
        "rows": len(rows),
        "labelled": 0,
        "human_checked": 0,
        "ready_for_training": False,
        "anchor_quotas": QUOTAS,
        "dimension_counts": dict(Counter(r.dimension.value for r in rows)),
        "corpus_sha256": hashlib.sha256(args.corpus.read_bytes()).hexdigest(),
        "held_out_sha256": hashlib.sha256(args.held_out.read_bytes()).hexdigest(),
        "candidates_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "scope": (
            "AI-authored proposed ideas/profiles/effort, with exact real excerpts. "
            "Lexical context selection is not a retrieval-quality benchmark. "
            "No label or human review is inferred."
        ),
    }
    (args.out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
