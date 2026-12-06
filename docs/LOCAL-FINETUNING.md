# Local experimental QLoRA

The pinned base is Qwen/Qwen2.5-1.5B-Instruct revision `989aa7980e4cf806f80c7fef2b1adb7bc71aa306` (Apache-2.0). Its downloaded files were SHA-256 verified. Training runs entirely offline on Nofal's RTX 5060 laptop, with optional Hub kernel loading disabled. Model weights, adapters, private inputs and virtual environments remain ignored.

The student prompt is scoring@v6: Unicode is preserved without changing source text, citations or teacher labels. The 300 AI-labelled dimension rows become 180 training and 20 validation role conversations, split by idea. All 60 human-held-out rows remain separate. The actual chat-template maximum is 2,631 tokens; the 3,072-token guard fails instead of truncating. Only assistant tokens contribute to training loss.

Coverage of scores 0ÃƒÂ¢Ã¢â€šÂ¬Ã¢â‚¬Å“5 is incomplete for five dimensions. Default preflight rejects this bundle. The explicit experimental switch permits research while recording `release_ready=false`; it never authorizes deployment. No generated label is called human review, and validation loss does not demonstrate held-out scoring quality.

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


## Manual platform screenshots

After results are complete, use PowerShell from this checkout to show `Get-Content docs/evidence/scoring/local-lora/training-run.json` (GPU, two epochs, validation losses and `release_ready=false`), then `ollama list` with both `scd-qwen-base:experiment-v1` and `scd-qwen-tuned:experiment-v1`. For container delivery show `kubectl --context scd-idea-generator -n idea-validator get deployment scorer-experiment` and the saved tuned-scorer smoke evidence when available. Keep evidence limitations visible; an imported model is not proof of improved scoring.


## Measured three-model comparison — 4 December 2026

All variants used the same 60 reserved inputs and unchanged human labels. The Qwen base and tuned variants share the pinned parent, Q8_0 format, ChatML template and decoding settings. This is a **post-calibration comparison**, not an untouched test. Original pre-calibration Gemini evidence remains intact.

| Metric | Qwen base | Qwen tuned | Gemini v6 |
|---|---:|---:|---:|
| Final rows passing validation | 40/60 | 54/60 | 60/60 |
| Numeric human labels scored | 2/13 | 8/13 | 0/13 |
| MAE on valid numeric pairs | 0.0 (2 pairs) | 1.0 (8 pairs) | unavailable |
| Within one, all 13 numeric labels | 15.38% | 46.15% | 0% |
| Correct abstention on 47 human abstentions | 53.19% | 38.30% | 87.23% |
| Mean role latency associated with each dimension | 3.675 s | 2.388 s | 2.053 s |

The MAEs use different valid-pair subsets and must not be compared without coverage. Raw local provider JSON parsed on 61/64 base attempts and 51/51 tuned attempts; final validation also checks schema and exact attributed support. All valid cited IDs existed in the corpus, which does not prove semantic relevance. Costs remain unmeasured.

Tuning improved structural validity and numeric coverage but reduced abstention correctness. For HR01-demand_pain, the human and base abstained because library descriptions did not establish student pain; the tuned model assigned 3 and inferred recurring exercise-search pain from an OpenAI library listing. This is a concrete non-improvement case. The deployment smoke also returned learning confidence 0.8 despite the prompt's caution about indirect evidence: confidence calibration and semantic support remain limitations. **Do not promote this experiment as release-ready.**

The isolated Kubernetes M10 container returned actual tuned-model scores with the recorded model digest and no Gemini fallback. Its external HTTPS attempt timed out. This verifies serving and isolation, not answer quality. See docs/evidence/scoring/local-lora for training, import, model comparison, non-improvement and container evidence.


## Offline M10t module image

`jobs/finetune/Dockerfile` packages the trainer separately from M10 serving. Its default is CUDA Torch 2.11.0+cu128. It includes the frozen training/validation files and reserved-input audit file, but no model weights, API credentials or previous outputs. Mount only the verified `data/models` directory read-only and a new training output directory writable. Network access is unnecessary and must remain disabled.

```powershell
$sha = git rev-parse HEAD
docker build -f jobs/finetune/Dockerfile --build-arg VCS_REF=$sha -t scd/finetune:$sha .
docker run --rm --network none --read-only --tmpfs /tmp scd/finetune:$sha --experimental-allow-coverage-gaps --preflight-only --out /tmp/check
docker run --rm --gpus all --network none --read-only --tmpfs /tmp --mount "type=bind,source=$((Resolve-Path data/models).Path),target=/app/data/models,readonly" --mount "type=bind,source=$((Resolve-Path outputs/finetune-container-smoke).Path),target=/data/training" scd/finetune:$sha --experimental-allow-coverage-gaps --max-steps 2 --out /data/training/run
```

Create the smoke output parent first; the run directory must not already exist. The two-step smoke verifies container/GPU execution only. It must never replace the completed native two-epoch experiment or its comparison results. The coverage override is explicit because the draft labels lack required score-level diversity; release readiness stays false. A default training run without that override rejects these gaps.

Hosted Actions uses a CPU Torch build of the same Dockerfile for offline dataset validation and vulnerability scanning. It cannot demonstrate GPU training. Laptop delivery builds the default CUDA artifact and scans that exact SHA-labelled image before any registry publication, failing on critical vulnerabilities or scanner failure.

Actual CUDA image smoke on source `713db90fcfc9181783e9509782e489f5095e5ac2` completed two steps offline in **135.53 seconds**, peaking at **6,551,944,192 GPU bytes**. The exact 11,777,999,432-byte artifact passed Trivy 0.77.0 with **zero CRITICAL findings**; this does not claim that lower severities or every security risk are absent. Source, image identity, packages and console hashes are in `docs/evidence/scoring/finetune-container.json`. The smoke remains experimental and release_ready=false.
