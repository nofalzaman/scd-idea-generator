"""Run a pinned, offline 4-bit LoRA experiment; never promote it automatically."""

import argparse
import importlib.metadata
import json
import os
import re
import subprocess
import time
from pathlib import Path

from training.data import assistant_tokens, preflight, sha


def source_commit() -> str:
    value = (
        os.environ.get("SOURCE_COMMIT")
        or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("A full source commit is required")
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--experimental-allow-coverage-gaps", action="store_true")
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--max-length", type=int, default=3072)
    args = parser.parse_args()
    train, validation, audit = preflight(".", args.experimental_allow_coverage_gaps)
    if args.preflight_only:
        print(json.dumps({**audit, "preflight_only": True}, indent=2), flush=True)
        return
    if args.out.exists():
        raise ValueError("Output directory must be new")
    source = json.loads(Path("data/models/qwen-base-source.json").read_text(encoding="utf-8"))
    if source["revision"] != "989aa7980e4cf806f80c7fef2b1adb7bc71aa306" or source.get("verified") is not True:
        raise ValueError("Unverified base model")
    base = Path("data/models/qwen-base")
    for name, info in source["files"].items():
        if sha(base / name) != info["verified_sha256"]:
            raise ValueError(f"Base model checksum changed: {name}")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        Trainer,
        TrainingArguments,
        set_seed,
    )

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU required for this 4-bit experiment")
    set_seed(42)
    tokenizer = AutoTokenizer.from_pretrained(base, local_files_only=True, trust_remote_code=False)
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"
    train_data = [assistant_tokens(tokenizer, row, args.max_length) for row in train]
    val_data = [assistant_tokens(tokenizer, row, args.max_length) for row in validation]
    args.out.mkdir(parents=True)
    audit.update(
        {
            "base": source,
            "source_commit": source_commit(),
            "gpu": torch.cuda.get_device_name(0),
            "cuda": torch.version.cuda,
            "packages": {
                p: importlib.metadata.version(p)
                for p in ["torch", "transformers", "peft", "accelerate", "bitsandbytes", "safetensors"]
            },
            "max_sequence_tokens": max(len(r["input_ids"]) for r in train_data + val_data),
            "training_examples": len(train_data),
            "validation_examples": len(val_data),
            "max_steps": args.max_steps,
            "status": "started",
        }
    )

    def save():
        (args.out / "run.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")

    save()
    started = time.perf_counter()
    try:
        model = AutoModelForCausalLM.from_pretrained(
            base,
            local_files_only=True,
            trust_remote_code=False,
            quantization_config=BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
            ),
            device_map={"": 0},
            dtype=torch.bfloat16,
            attn_implementation="sdpa",
            use_kernels=False,
        )
        params = sum(p.numel() for p in model.parameters())
        model = prepare_model_for_kbit_training(model, gradient_checkpointing_kwargs={"use_reentrant": False})
        model = get_peft_model(
            model,
            LoraConfig(
                r=8,
                lora_alpha=16,
                lora_dropout=0.05,
                target_modules="all-linear",
                bias="none",
                task_type="CAUSAL_LM",
            ),
        )
        model.config.use_cache = False
        audit["trainable_parameters"] = sum(p.numel() for p in model.parameters() if p.requires_grad)
        audit["loaded_quantized_parameter_count"] = params

        def collate(batch):
            length = max(len(r["input_ids"]) for r in batch)
            return {
                key: torch.tensor([r[key] + [pad] * (length - len(r[key])) for r in batch])
                for key, pad in [
                    ("input_ids", tokenizer.pad_token_id),
                    ("attention_mask", 0),
                    ("labels", -100),
                ]
            }

        config = TrainingArguments(
            output_dir=str(args.out / "checkpoints"),
            num_train_epochs=2,
            max_steps=args.max_steps,
            per_device_train_batch_size=1,
            per_device_eval_batch_size=1,
            gradient_accumulation_steps=8,
            learning_rate=2e-4,
            warmup_steps=5,
            bf16=True,
            optim="adamw_torch",
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            eval_strategy="epoch",
            save_strategy="epoch",
            save_total_limit=1,
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            greater_is_better=False,
            report_to=[],
            logging_steps=1,
            disable_tqdm=True,
            dataloader_num_workers=0,
            seed=42,
            prediction_loss_only=True,
        )
        audit["training_arguments"] = config.to_dict()
        save()
        trainer = Trainer(
            model=model,
            args=config,
            train_dataset=train_data,
            eval_dataset=val_data,
            data_collator=collate,
            processing_class=tokenizer,
        )
        result = trainer.train()
        trainer.save_model(str(args.out / "adapter"))
        tokenizer.save_pretrained(args.out / "adapter")
        audit.update(
            status="complete",
            train_metrics=result.metrics,
            validation_metrics=trainer.evaluate(),
            log_history=trainer.state.log_history,
            peak_gpu_bytes=torch.cuda.max_memory_allocated(),
        )
    except Exception as error:
        audit.update(status="failed", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        audit["elapsed_seconds"] = time.perf_counter() - started
        save()


if __name__ == "__main__":
    main()
