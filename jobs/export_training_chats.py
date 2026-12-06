"""Audit teacher drafts and export student chat data without using held-out labels."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, cast

from jobs.draft_training_labels import digest
from jobs.prepare_scoring_data import check_separation
from jobs.scoring_evaluation import DraftScore, Example, read_examples, readiness, verify_corpus
from services.scorer.api import PROMPT_VERSION, messages
from shared.contracts import IdeaCard
from shared.guardrails import Support, check_support
from shared.scoring import ROLES, Role, ScoreReply, ScoreRequest, validate_scores


def request_for(row: Example) -> ScoreRequest:
    role = next(name for name, dimensions in ROLES.items() if row.dimension in dimensions)
    return ScoreRequest(role=cast(Role, role), idea=row.idea, profile=row.profile, evidence=row.evidence)


def assemble(
    original: list[Example], held: list[Example], batches: list[Path], diagnostics: int = 0
) -> tuple[list[Example], dict[str, Any], list[dict[str, Any]]]:
    check_separation(original, held)
    if diagnostics < 0 or any(
        r.human is not None or r.draft is not None or r.origin != "ai_draft" for r in original
    ):
        raise ValueError("Original candidates must be unlabelled; diagnostic count must be nonnegative")
    by_id = {r.example_id: r for r in original}
    labelled = {r.example_id: r.model_copy(deep=True) for r in original}
    sources: dict[str, Any] = {}
    provenance: dict[str, int] = {}
    teachers: dict[str, Any] = {}
    attempts = diagnostics
    for index, batch in enumerate(batches):
        meta = json.loads((batch / "inputs.json").read_text(encoding="utf-8"))
        rows = read_examples(batch / "training-labelled.jsonl")
        if (
            digest([r.model_copy(update={"draft": None}).model_dump(mode="json") for r in rows])
            != meta["candidate_sha256"]
        ):
            raise ValueError("Teacher batch input identity changed")
        if digest([r.model_dump(mode="json") for r in held]) != meta["held_out_sha256"]:
            raise ValueError("Teacher batch held-out reservation changed")
        raw_journal = (batch / "calls.jsonl").read_bytes()
        journal = [json.loads(line) for line in raw_journal.decode().splitlines()]
        if any(
            type(item.get("attempts_charged")) is not int or item["attempts_charged"] not in (1, 2)
            for item in journal
        ):
            raise ValueError("Invalid provider-attempt ledger entry")
        attempts += sum(item["attempts_charged"] for item in journal)
        good = {item["request_sha256"]: item["reply"] for item in journal if item.get("success")}
        sources[str(index)] = {
            "provider_identity": meta["provider_identity"],
            "journal_sha256": hashlib.sha256(raw_journal).hexdigest(),
            "candidate_sha256": meta["candidate_sha256"],
        }
        for row in rows:
            base = by_id.get(row.example_id)
            if base is None or row.model_dump(exclude={"draft"}) != base.model_dump(exclude={"draft"}):
                raise ValueError("A teacher batch changed an original input or human review")
            if row.draft is None:
                continue
            request = request_for(row)
            key = digest(request.model_dump(mode="json"))
            if key not in good:
                raise ValueError("Draft has no validated teacher response")
            reply = ScoreReply.model_validate(good[key])
            validate_scores(request, reply.scores)
            if reply.error or any(
                s.model != meta["provider_identity"]["model"]
                or s.features.get("hosted_identity") != meta["provider_identity"]
                for s in reply.scores
            ):
                raise ValueError("Teacher response identity or success state differs")
            for score in reply.scores:
                if score.score is not None and not check_support(
                    [Support.model_validate(x) for x in score.features.get("support", [])],
                    score.evidence_ids,
                    request.evidence,
                ):
                    raise ValueError("Teacher numeric target lacks exact source support")
            score = next(s for s in reply.scores if s.dimension == row.dimension)
            expected = DraftScore(
                provider_model=score.model,
                score=score.score,
                evidence_ids=score.evidence_ids,
                reason=score.reason,
            )
            if row.draft != expected:
                raise ValueError("Draft differs from the validated teacher target")
            previous = labelled[row.example_id].draft
            if previous is not None:
                if previous != row.draft:
                    raise ValueError("Refuse to overwrite an accepted teacher label")
                continue
            labelled[row.example_id].draft = row.draft
            provenance[row.example_id] = index
            teachers[row.example_id] = score
    if attempts > 400:
        raise ValueError("Combined provider-attempt cap exceeded")
    result = [labelled[r.example_id] for r in original]
    if any(r.draft is None for r in result):
        raise ValueError("Training labels are incomplete")
    grouped: dict[str, list[Example]] = {}
    for row in result:
        grouped.setdefault(digest(request_for(row).model_dump(mode="json")), []).append(row)
    chats = []
    for key, group in grouped.items():
        request = request_for(group[0])
        if {r.dimension for r in group} != set(ROLES[request.role]):
            raise ValueError("Training role is missing a dimension target")
        targets = []
        for dimension in ROLES[request.role]:
            row = next(r for r in group if r.dimension == dimension)
            score = teachers[row.example_id]
            targets.append(
                {
                    "dimension": score.dimension.value,
                    "score": score.score,
                    "confidence": score.confidence,
                    "evidence_ids": score.evidence_ids,
                    "reason": score.reason,
                    "support": score.features.get("support", []),
                }
            )
        chats.append(
            {
                "idea_id": group[0].idea_id,
                "example_ids": [r.example_id for r in group],
                "request_sha256": key,
                "messages": [
                    *messages(request),
                    {"role": "assistant", "content": json.dumps({"scores": targets}, ensure_ascii=False)},
                ],
            }
        )
    report = {
        "provider_attempts_charged": attempts,
        "diagnostic_attempts": diagnostics,
        "teacher_sources": sources,
        "row_provenance": provenance,
        "student_prompt_version": PROMPT_VERSION,
        "human_labels_used_for_training": 0,
        "label_counts": dict(Counter(str(r.draft.score) for r in result if r.draft)),
        "readiness": readiness(result, held),
        "cost_usd": None,
    }
    return result, report, chats


def partition_chats(chats: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ideas = sorted({r["idea_id"] for r in chats}, key=lambda key: digest("inner-validation@v1:" + key))
    if len(ideas) < 2:
        raise ValueError("Training and validation require distinct ideas")
    validation = set(ideas[: max(1, round(len(ideas) * 0.1))])
    return (
        [row for row in chats if row["idea_id"] not in validation],
        [row for row in chats if row["idea_id"] in validation],
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", type=Path, action="append", required=True)
    parser.add_argument("--diagnostic-attempts", type=int, default=0)
    parser.add_argument("--candidates", type=Path, default=Path("eval/scoring/training-candidates.jsonl"))
    parser.add_argument("--held-out", type=Path, default=Path("eval/scoring/human-held-out.jsonl"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    original, held = read_examples(args.candidates), read_examples(args.held_out)
    cards = [
        IdeaCard.model_validate_json(line)
        for line in Path("data/snapshots/public-cards.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verify_corpus(original + held, cards)
    rows, report, chats = assemble(original, held, args.batch, args.diagnostic_attempts)
    train, validation = partition_chats(chats)
    args.out.mkdir(parents=True, exist_ok=False)
    files = {
        "training-labelled": [row.model_dump(mode="json") for row in rows],
        "train-chat": train,
        "validation-chat": validation,
    }
    hashes = {}
    for name, values in files.items():
        path = args.out / (name + ".jsonl")
        path.write_text("".join(json.dumps(row) + "\n" for row in values), encoding="utf-8", newline="\n")
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    report.update(
        {
            "files_sha256": hashes,
            "train_role_examples": len(train),
            "validation_role_examples": len(validation),
            "train_ideas": sorted({r["idea_id"] for r in train}),
            "validation_ideas": sorted({r["idea_id"] for r in validation}),
            "candidate_file_sha256": hashlib.sha256(args.candidates.read_bytes()).hexdigest(),
            "held_out_file_sha256": hashlib.sha256(args.held_out.read_bytes()).hexdigest(),
            "scope": (
                "AI teacher labels and role-level SFT chats. Held-out human labels are not training targets. "
                "Incomplete score-level coverage remains a release blocker."
            ),
        }
    )
    (args.out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: report[k]
                for k in [
                    "provider_attempts_charged",
                    "human_labels_used_for_training",
                    "train_role_examples",
                    "validation_role_examples",
                    "readiness",
                ]
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
