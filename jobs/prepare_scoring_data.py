"""Prepare an immutable training/test bundle with explicit held-out reservations."""

import argparse
import hashlib
import json
from pathlib import Path

from jobs.scoring_evaluation import Example, fingerprint, read_examples, readiness, verify_corpus
from shared.contracts import IdeaCard


def check_separation(train: list[Example], test: list[Example]) -> None:
    ids = {r.idea_id for r in test}
    texts = {fingerprint(r.idea) for r in test}
    if any(r.idea_id in ids or fingerprint(r.idea) in texts for r in train):
        raise ValueError("Training contains a held-out idea or wording alias")
    all_rows = train + test
    if len({r.example_id for r in all_rows}) != len(all_rows):
        raise ValueError("Duplicate example IDs")
    if not test or any(r.human is None for r in test):
        raise ValueError("Held-out rows require actual human reviews")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--training", type=Path, required=True)
    parser.add_argument("--held-out", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--corpus", type=Path, default=Path("data/snapshots/public-cards.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    train, test = read_examples(args.training), read_examples(args.held_out)
    check_separation(train, test)
    cards = [
        IdeaCard.model_validate_json(line)
        for line in args.corpus.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(train + test, cards)
    report = readiness(train, test)
    args.out.mkdir(parents=True, exist_ok=False)
    for name, rows in (("train", train), ("test", test)):
        (args.out / f"{name}.jsonl").write_text(
            "".join(r.model_dump_json() + "\n" for r in rows), encoding="utf-8", newline="\n"
        )
    manifest = {
        "split_policy": "Explicit human-held-out ideas excluded from training",
        "corpus_sha256": hashlib.sha256(args.corpus.read_bytes()).hexdigest(),
        **{
            f"{name}_sha256": hashlib.sha256((args.out / f"{name}.jsonl").read_bytes()).hexdigest()
            for name in ("train", "test")
        },
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (args.out / "readiness.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
