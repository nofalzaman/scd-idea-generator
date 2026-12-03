# Local experimental QLoRA

The pinned base is Qwen/Qwen2.5-1.5B-Instruct revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306` (Apache-2.0). Its downloaded files were SHA-256 verified. Training runs entirely offline on Nofal's RTX 5060 laptop, with optional Hub kernel loading disabled. Model weights, adapters, private inputs and virtual environments remain ignored.

The student prompt is scoring@v6: Unicode is preserved without changing source text, citations or teacher labels. The 300 AI-labelled dimension rows become 180 training and 20 validation role conversations, split by idea. All 60 human-held-out rows remain separate. The actual chat-template maximum is 2,631 tokens; the 3,072-token guard fails instead of truncating. Only assistant tokens contribute to training loss.

Coverage of scores 0â€“5 is incomplete for five dimensions. Default preflight rejects this bundle. The explicit experimental switch permits research while recording `release_ready=false`; it never authorizes deployment. No generated label is called human review, and validation loss does not demonstrate held-out scoring quality.

Create an isolated Python 3.12 environment. Install CUDA PyTorch from `https://download.pytorch.org/whl/cu128` and the versions in `training/requirements-lock.txt` (the `+cu128` build requires that index). This environment is separate from the application dependencies.

Commands from the repository root:

```powershell
..\scd-training-venv\Scripts\python.exe -m training.train_lora --experimental-allow-coverage-gaps --out outputs/lora-full-v1
..\scd-training-venv\Scripts\python.exe -m training.merge_adapter --run outputs/lora-full-v1 --out outputs/qwen-merged-v1
```

Settings: NF4 double quantization, BF16 compute, rank 8 / alpha 16 / dropout 0.05, all linear layers, batch 1 with accumulation 8, two epochs, learning rate 0.0002, warmup 5 updates, seed 42. Checkpoints are selected only by inner validation loss. The run records actual package versions, GPU, hashes, arguments, logs, elapsed time and failures. Model export refuses smoke-only or incomplete runs and checks disk space before writing the merged FP16 model.

The two-step GPU smoke test completed successfully after disabling an unavailable optional Hub kernel. The full two-epoch experiment completed on 4 December in 880 seconds including final evaluation. It trained 9,232,384 adapter parameters; peak allocated GPU memory was 7,523,646,976 bytes. Inner validation loss was 0.56874 after epoch one and 0.52358 after epoch two. These are not held-out scoring-quality results. The base and tuned GGUF models are imported under isolated experiment names; the default student-facing model remains unchanged. A fair base/tuned comparison must use the same Qwen base, prompt, held-out inputs and decoding settings. The earlier llama3.2 model is not the parent of this adapter. Original Gemini held-out results remain preserved; future post-calibration comparisons must be identified as such.


## GGUF compatibility and import

The installed Ollama 0.40.18 rejected direct Qwen2 safetensors import. Conversion instead used official llama.cpp revision `8c9895f1b54f712dcb8b06c4b0d80415952fa8a2`, with no remote model code or online model loading. Both the pinned base and merged tuned model were converted to **Q8_0** using identical converter settings. The explicit Ollama ChatML template matches the training message boundary. Import evidence records model digests and GGUF hashes. No weights are committed.

```powershell
python outputs/llama.cpp/convert_hf_to_gguf.py data/models/qwen-base --outtype q8_0 --outfile outputs/ollama-experiment/base-q8.gguf
python outputs/llama.cpp/convert_hf_to_gguf.py outputs/qwen-merged-v1 --outtype q8_0 --outfile outputs/ollama-experiment/tuned-q8.gguf
python -m training.import_ollama --kind base --gguf outputs/ollama-experiment/base-q8.gguf --out outputs/ollama-experiment/base-import
python -m training.import_ollama --kind tuned --gguf outputs/ollama-experiment/tuned-q8.gguf --out outputs/ollama-experiment/tuned-import
```

Use the isolated training environment for converter commands and install its small sentencepiece/protobuf/requests dependencies; `training/conversion-requirements-lock.txt` records the actual environment after conversion. The earlier training lock and actual run package record remain unchanged.
