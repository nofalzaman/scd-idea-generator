"""Import a local GGUF as an isolated experiment with an explicit ChatML template."""

import argparse
import json
import subprocess
from pathlib import Path

from training.data import sha

TEMPLATE = (
    "{{ range .Messages }}<|im_start|>{{ .Role }}\n{{ .Content }}<|im_end|>\n{{ end }}<|im_start|>assistant\n"
)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--gguf", type=Path, required=True)
    p.add_argument("--kind", choices=["base", "tuned"], required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise ValueError("Use a new import evidence directory")
    with args.gguf.open("rb") as stream:
        if stream.read(4) != b"GGUF":
            raise ValueError("GGUF model required")
    args.out.mkdir(parents=True)
    model = f"scd-qwen-{args.kind}:experiment-v1"
    modelfile = args.out / "Modelfile"
    modelfile.write_text(
        'FROM "'
        + args.gguf.resolve().as_posix()
        + '"\nTEMPLATE """'
        + TEMPLATE
        + '"""\nPARAMETER stop "<|im_end|>"\nPARAMETER stop "<|im_start|>"\n'
        "PARAMETER temperature 0\nPARAMETER seed 42\nPARAMETER num_ctx 8192\n",
        encoding="utf-8",
        newline="\n",
    )
    subprocess.run(["ollama", "create", model, "--file", str(modelfile)], check=True)
    import urllib.request

    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=15) as response:
        tags = json.load(response)
    digest = next(row["digest"] for row in tags["models"] if row["name"] == model)
    converter = subprocess.check_output(
        ["git", "-C", "outputs/llama.cpp", "rev-parse", "HEAD"], text=True
    ).strip()
    report = {
        "model": model,
        "model_digest": digest,
        "gguf_sha256": sha(args.gguf),
        "quantization": "Q8_0",
        "converter_repository": "https://github.com/ggml-org/llama.cpp",
        "converter_revision": converter,
        "modelfile_sha256": sha(modelfile),
        "release_ready": False,
        "scope": "Isolated local experiment; default student-facing model unchanged",
    }
    (args.out / "import.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
