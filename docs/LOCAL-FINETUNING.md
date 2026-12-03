# Local experimental QLoRA

The pinned base is Qwen/Qwen2.5-1.5B-Instruct revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306` (Apache-2.0). Its downloaded files were SHA-256 verified. Training runs entirely offline on Nofal's RTX 5060 laptop, with optional Hub kernel loading disabled. Model weights, adapters, private inputs and virtual environments remain ignored.

The student prompt is scoring@v6: Unicode is preserved without changing source text, citations or teacher labels. The 300 AI-labelled dimension rows become 180 training and 20 validation role conversations, split by idea. All 60 human-held-out rows remain separate. The actual chat-template maximum is 2,631 tokens; the 3,072-token guard fails instead of truncating. Only assistant tokens contribute to training loss.

Coverage of scores 0–5 is incomplete for five dimensions. Default preflight rejects this bundle. The explicit experimental switch permits research while recording `release_ready=false`; it never authorizes deployment. No generated label is called human review, and validation loss does not demonstrate held-out scoring quality.

Create an isolated Python 3.12 environment. Install CUDA PyTorch from `https://download.pytorch.org/whl/cu128` and the versions in `training/requirements-lock.txt` (the `+cu128` build requires that index). This environment is separate from the application dependencies.

Commands from the repository root:

```powershell
..\scd-training-venv\Scripts\python.exe -m training.train_lora --experimental-allow-coverage-gaps --out outputs/lora-full-v1
..\scd-training-venv\Scripts\python.exe -m training.merge_adapter --run outputs/lora-full-v1 --out outputs/qwen-merged-v1
```

Settings: NF4 double quantization, BF16 compute, rank 8 / alpha 16 / dropout 0.05, all linear layers, batch 1 with accumulation 8, two epochs, learning rate 0.0002, warmup 5 updates, seed 42. Checkpoints are selected only by inner validation loss. The run records actual package versions, GPU, hashes, arguments, logs, elapsed time and failures. Model export refuses smoke-only or incomplete runs and checks disk space before writing the merged FP16 model.

The two-step GPU smoke test completed successfully after disabling an unavailable optional Hub kernel. The full run is in progress; no completed training, quality improvement or Ollama deployment is claimed yet. A fair base/tuned comparison must use the same Qwen base, prompt, held-out inputs and decoding settings. The earlier llama3.2 model is not the parent of this adapter. Original Gemini held-out results remain preserved; future post-calibration comparisons must be identified as such.
