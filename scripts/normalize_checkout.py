"""Restore LF copies only when they differ from Git solely by CRLF conversion."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = {".html", ".css", ".js", ".mjs", ".ts", ".tsx", ".json"}


def normalize(path: Path, expected: bytes) -> bool:
    raw = path.read_bytes()
    if raw == expected:
        return False
    if raw.replace(b"\r\n", b"\n") != expected:
        raise ValueError("Refuse to normalize a semantic source change: " + str(path))
    path.write_bytes(expected)
    return True


def main() -> None:
    files = (
        subprocess.check_output(["git", "ls-files", "-z", "--", "services/ui"], cwd=ROOT).decode().split("\0")
    )
    changed = []
    for name in files:
        if not name or Path(name).suffix not in TEXT:
            continue
        expected = subprocess.check_output(["git", "show", "HEAD:" + name], cwd=ROOT)
        if normalize(ROOT / name, expected):
            changed.append(name)
    refresh = subprocess.run(["git", "update-index", "--refresh"], cwd=ROOT)
    if refresh.returncode not in (0, 1):
        raise RuntimeError("Git index refresh failed")
    subprocess.run(["git", "diff", "--exit-code"], cwd=ROOT, check=True)
    print(json.dumps({"normalized_checkout_files": changed}))


if __name__ == "__main__":
    main()
