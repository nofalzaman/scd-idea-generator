"""Build each deployable module from an explicitly committed source tree."""

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def modules() -> list[tuple[str, Path]]:
    files = sorted([*ROOT.glob("services/*/Dockerfile"), *ROOT.glob("jobs/*/Dockerfile")])
    found = [(p.parent.name, p) for p in files]
    if not found or len({name for name, _ in found}) != len(found):
        raise ValueError("Module image names must be present and unique")
    if any(not re.fullmatch(r"[a-z][a-z0-9-]*", name) for name, _ in found):
        raise ValueError("Invalid module image name")
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", help="Load images into this existing minikube profile after building")
    args = parser.parse_args()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
    if dirty:
        raise SystemExit("Commit or separate pending files first; refuse to mislabel dirty source with a SHA")
    tag = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for name, dockerfile in modules():
        image = f"scd/{name}:{tag}"
        subprocess.run(
            [
                "docker",
                "build",
                "--file",
                str(dockerfile),
                "--build-arg",
                f"VCS_REF={tag}",
                "--tag",
                image,
                str(ROOT),
            ],
            check=True,
        )
        if args.context:
            subprocess.run(["minikube", "-p", args.context, "image", "load", image], check=True)
        print(f"Built {image}", flush=True)


if __name__ == "__main__":
    main()
