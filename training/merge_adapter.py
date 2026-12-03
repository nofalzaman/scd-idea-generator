"""Merge a completed experimental adapter into its exact pinned base, on CPU."""

import argparse
import gc
import json
import shutil
from pathlib import Path

from training.data import sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run = json.loads((args.run / "run.json").read_text())
    if run["status"] != "complete" or run["max_steps"] != -1:
        raise ValueError("Only a completed full experiment can be exported")
    if args.out.exists():
        raise ValueError("Export directory must be new")
    parent = args.out.parent.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(parent).free < 5 * 1024**3:
        raise ValueError("At least 5 GiB free space required before full model export")
    base = Path("data/models/qwen-base")
    for name, info in run["base"]["files"].items():
        if sha(base / name) != info["verified_sha256"]:
            raise ValueError("Pinned base file changed: " + name)
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model = AutoModelForCausalLM.from_pretrained(
        base,
        dtype=torch.float16,
        device_map={"": "cpu"},
        local_files_only=True,
        trust_remote_code=False,
        use_kernels=False,
    )
    tuned = PeftModel.from_pretrained(model, args.run / "adapter", local_files_only=True)
    merged = tuned.merge_and_unload(safe_merge=True)
    merged.save_pretrained(args.out, safe_serialization=True)
    tokenizer = AutoTokenizer.from_pretrained(args.run / "adapter", local_files_only=True)
    tokenizer.save_pretrained(args.out)
    report = {
        "training_run_sha256": sha(args.run / "run.json"),
        "release_ready": run["release_ready"],
        "base_revision": run["base"]["revision"],
        "files_sha256": {p.name: sha(p) for p in args.out.iterdir() if p.is_file()},
        "scope": "Experimental merged model; held-out comparison and release review still required",
    }
    (args.out / "export.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    del merged, tuned, model
    gc.collect()
    print(json.dumps({"exported": str(args.out), "release_ready": run["release_ready"]}))


if __name__ == "__main__":
    main()
