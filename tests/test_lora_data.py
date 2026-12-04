import shutil
from pathlib import Path

import pytest

from training.data import assistant_tokens, preflight


def test_incomplete_coverage_cannot_silently_be_release_ready():
    with pytest.raises(ValueError, match="Incomplete score-level coverage"):
        preflight(".")
    train, validation, audit = preflight(".", experimental=True)
    assert len(train) == 180 and len(validation) == 20
    assert audit["release_ready"] is False and audit["held_out_used_for_training"] is False


def test_modified_targets_fail_before_training(tmp_path):
    target = tmp_path / "eval/scoring"
    shutil.copytree(Path("eval/scoring"), target)
    with (target / "train-chat.jsonl").open("a", encoding="utf-8") as stream:
        stream.write("{}\n")
    with pytest.raises(ValueError, match="Changed training artifact"):
        preflight(tmp_path, experimental=True)


def test_assistant_mask_and_overlength_are_checked_without_truncation():
    class Tokenizer:
        def apply_chat_template(self, messages, tokenize, add_generation_prompt, return_dict):
            return [1, 2] if add_generation_prompt else [1, 2, 3, 4]

    chat = {"messages": [{"role": "user"}, {"role": "assistant"}]}
    assert assistant_tokens(Tokenizer(), chat, 4)["labels"] == [-100, -100, 3, 4]
    with pytest.raises(ValueError, match="no truncation"):
        assistant_tokens(Tokenizer(), chat, 3)


def test_training_container_requires_a_real_source_identity(monkeypatch):
    from training.train_lora import source_commit

    monkeypatch.setenv("SOURCE_COMMIT", "a" * 40)
    assert source_commit() == "a" * 40
    monkeypatch.setenv("SOURCE_COMMIT", "main")
    with pytest.raises(ValueError, match="full source commit"):
        source_commit()
