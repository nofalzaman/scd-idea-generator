"""Prepare a private controller home and exact plugins without printing credentials."""

import argparse
import json
import secrets
import subprocess
from pathlib import Path

from scripts.build_images import ROOT

IMAGE = (
    "jenkins/jenkins:2.580.2-lts-jdk21"
    "@sha256:74401de6a6f92e1afe1b02d1c8e3d0c33f263bfb5275dd8813f9150355f2367b"
)


def private_home(path: Path, allowed: Path) -> Path:
    home = path.resolve()
    if not home.is_relative_to(allowed.resolve()) or home == allowed.resolve():
        raise ValueError("Use a private directory inside project outputs")
    home.mkdir(parents=True, exist_ok=True)
    account = home / "local-account.json"
    if account.exists():
        value = json.loads(account.read_text(encoding="utf-8"))
        if value.get("username") != "nofal-admin" or len(value.get("password", "")) < 32:
            raise ValueError("Existing local account needs review; not overwritten")
    else:
        with account.open("x", encoding="utf-8") as stream:
            json.dump({"username": "nofal-admin", "password": secrets.token_urlsafe(32)}, stream)
            stream.write("\n")
    return home


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=ROOT / "outputs/controller-home")
    args = parser.parse_args()
    home = private_home(args.home, ROOT / "outputs")
    plugins = ROOT / "infra/jenkins/plugins.txt"
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--user",
            "1000:1000",
            "--mount",
            f"type=bind,source={home},target=/var/jenkins_home",
            "--mount",
            f"type=bind,source={plugins},target=/tmp/plugins.txt,readonly",
            IMAGE,
            "jenkins-plugin-cli",
            "--plugin-file",
            "/tmp/plugins.txt",
            "--plugin-download-directory",
            "/var/jenkins_home/plugins",
            "--latest=false",
        ],
        check=True,
    )
    print(
        json.dumps(
            {
                "home": str(home),
                "account_file": str(home / "local-account.json"),
                "plugins_pinned": True,
                "credential_values_printed": False,
            }
        )
    )


if __name__ == "__main__":
    main()
