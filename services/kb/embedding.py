"""CPU embeddings from an explicitly seeded, offline ONNX artifact."""

import hashlib
from pathlib import Path

from fastembed import TextEmbedding

REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
DEFAULT_PATH = Path("data/models/embedding/models--Qdrant--bge-small-en-v1.5-onnx-Q/snapshots") / REVISION


class LocalEmbedding:
    def __init__(self, path: Path = DEFAULT_PATH) -> None:
        files = [
            "model_optimized.onnx",
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        ]
        checksum = hashlib.sha256()
        for name in files:
            checksum.update(name.encode())
            with (path / name).open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    checksum.update(block)
        self.version = f"bge-small-en-v1.5:{checksum.hexdigest()}"
        self.model = TextEmbedding(
            "BAAI/bge-small-en-v1.5",
            specific_model_path=str(path),
            local_files_only=True,
            threads=2,
            providers=["CPUExecutionProvider"],
        )

    def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        values = (
            self.model.query_embed(texts, batch_size=16)
            if query
            else self.model.passage_embed(texts, batch_size=16)
        )
        return [vector.tolist() for vector in values]
