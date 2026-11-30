"""Prepare and verify the public model during build/setup, never at pod runtime."""

import argparse
import hashlib
from pathlib import Path

from huggingface_hub import snapshot_download

REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
EXPECTED = "5c3a5c6cd05440e40f541a03b4bf8a967a2fefaf042a411f6165a741edd87ff4"
FILES = [
    "model_optimized.onnx",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot_download(
        repo_id="Qdrant/bge-small-en-v1.5-onnx-Q",
        revision=REVISION,
        allow_patterns=FILES,
        local_dir=str(args.output),
        token=False,
    )
    checksum = hashlib.sha256()
    for name in FILES:
        checksum.update(name.encode())
        with (args.output / name).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
    if checksum.hexdigest() != EXPECTED:
        raise ValueError("Embedding artifact verification failed")
    print(f"Verified embedding artifact {REVISION}: {EXPECTED}")


if __name__ == "__main__":
    main()
