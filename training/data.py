import hashlib
import json
from pathlib import Path


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def preflight(root, experimental=False):
    root = Path(root)
    manifest = json.loads((root / "eval/scoring/training-labelled.manifest.json").read_text())
    for name, expected in manifest["files_sha256"].items():
        if sha(root / f"eval/scoring/{name}.jsonl") != expected:
            raise ValueError(f"Changed training artifact: {name}")
    held_path = root / "eval/scoring/human-held-out.jsonl"
    if sha(held_path) != manifest["held_out_file_sha256"]:
        raise ValueError("Changed held-out artifact")
    labelled = rows(root / "eval/scoring/training-labelled.jsonl")
    held = rows(held_path)
    if len(labelled) < 300 or sum(r.get("human") is not None for r in held) < 60:
        raise ValueError("Insufficient labelled or human-checked examples")
    if any(r.get("human") is not None or r.get("origin") != "ai_draft" for r in labelled):
        raise ValueError("Training targets must remain explicitly AI drafts")
    if any(r.get("draft") is None for r in labelled):
        raise ValueError("Unlabelled training row")
    train = rows(root / "eval/scoring/train-chat.jsonl")
    validation = rows(root / "eval/scoring/validation-chat.jsonl")
    idea_sets = [{r["idea_id"] for r in group} for group in (train, validation, held)]
    if any(idea_sets[i] & idea_sets[j] for i, j in ((0, 1), (0, 2), (1, 2))):
        raise ValueError("Idea overlap across training, validation or held-out")

    def normalized(text):
        return " ".join(text.casefold().split())

    if {normalized(r["idea"]["text"]) for r in labelled} & {normalized(r["idea"]["text"]) for r in held}:
        raise ValueError("Held-out wording leaked into training")
    ids = [i for r in train + validation for i in r["example_ids"]]
    if len(ids) != len(set(ids)) or set(ids) != {r["example_id"] for r in labelled}:
        raise ValueError("Chat targets do not cover training labels exactly once")
    for chat in train + validation:
        if [m["role"] for m in chat["messages"]] != ["system", "user", "assistant"]:
            raise ValueError("Unexpected chat roles")
    ready = manifest["readiness"]["ready"] is True
    if not ready and not experimental:
        raise ValueError("Incomplete score-level coverage; experimental flag required, release stays blocked")
    return (
        train,
        validation,
        {
            "release_ready": ready,
            "experimental": not ready,
            "manifest_sha256": sha(root / "eval/scoring/training-labelled.manifest.json"),
            "held_out_used_for_training": False,
            "limitations": manifest["readiness"]["needs_human"],
        },
    )


def assistant_tokens(tokenizer, chat, limit):
    messages = chat["messages"]
    prefix = tokenizer.apply_chat_template(
        messages[:-1], tokenize=True, add_generation_prompt=True, return_dict=False
    )
    full = tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=False, return_dict=False
    )
    if full[: len(prefix)] != prefix or len(full) <= len(prefix):
        raise ValueError("Assistant boundary is not an exact token prefix")
    if len(full) > limit:
        raise ValueError(f"Example exceeds token limit: {len(full)} > {limit}; no truncation allowed")
    return {
        "input_ids": full,
        "attention_mask": [1] * len(full),
        "labels": [-100] * len(prefix) + full[len(prefix) :],
    }
