"""Render from the repository-root kustomization, then replace only image placeholders."""

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render(tag: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", tag):
        raise ValueError("Use a full 40-character commit SHA, never latest or an uncommitted label")
    text = subprocess.check_output(["kubectl", "kustomize", str(ROOT)], text=True, encoding="utf-8")
    return text.replace(":COMMIT_SHA", ":" + tag)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    text = render(args.tag)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"Rendered SHA-tagged manifests to {args.out}")


if __name__ == "__main__":
    main()
