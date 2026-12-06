"""Start a hidden native Windows agent for the loopback container controller."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:18080"
NODE = "nofal-laptop"


def clean_environment(source: dict[str, str]) -> dict[str, str]:
    private = {
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "SERVICE_TOKEN",
        "DOCKER_AUTH_CONFIG",
        "GIT_ASKPASS",
        "SSH_ASKPASS",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "SSH_AUTH_SOCK",
        "KUBECONFIG",
    }
    return {
        k: v
        for k, v in source.items()
        if not k.startswith("GIT_CONFIG_")
        and k not in private
        and not k.endswith(("_TOKEN", "_API_KEY", "_SECRET", "_PASSWORD"))
    }


def agent_secret(xml: str) -> str:
    arguments = [item.text or "" for item in ET.fromstring(xml).iter("argument")]
    if len(arguments) < 2 or arguments[1] != NODE or not re.fullmatch(r"[0-9a-f]{64}", arguments[0]):
        raise ValueError("Unexpected authenticated agent launch descriptor")
    return arguments[0]


def existing_agent(root: Path) -> int | None:
    pid_file = root / "agent.pid"
    if not pid_file.exists():
        return None
    pid = int(pid_file.read_text(encoding="ascii"))
    jar = str(root / "agent.jar").replace("'", "''")
    code = (
        f"$ErrorActionPreference='Stop'; $p=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; "
        f"if ($p -and $p.CommandLine.IndexOf('{jar}',[StringComparison]::OrdinalIgnoreCase) -ge 0) "
        "{ 'True' } else { 'False' }"
    )
    active = (
        subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", code],
            text=True,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        == "True"
    )
    if active:
        return pid
    pid_file.unlink()
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--agent-root", type=Path, required=True)
    parser.add_argument("--account-file", type=Path)
    parser.add_argument("--java", type=Path)
    args = parser.parse_args()
    if os.name != "nt":
        raise ValueError("The platform agent must run on NofalÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢s Windows laptop")
    root = args.agent_root.resolve()
    if not root.is_relative_to((Path.home() / "Documents/Codex").resolve()):
        raise ValueError("Agent directory must stay inside the Codex workspace")
    root.mkdir(parents=True, exist_ok=True)
    pid_file = root / "agent.pid"
    active = existing_agent(root)
    if active is not None:
        print(json.dumps({"node": NODE, "pid": active, "already_running": True}))
        return
    runtime = args.runtime.resolve()
    account_file = args.account_file or runtime / "home/local-account.json"
    account = json.loads(account_file.read_text(encoding="utf-8"))
    portable = list((runtime / "jre").glob("*/bin/java.exe"))
    java = args.java or (portable[0] if len(portable) == 1 else shutil.which("java"))
    if not java or not Path(java).is_file():
        raise ValueError("Java 21 or the verified portable runtime is required")
    version = subprocess.check_output(
        [str(java), "-version"],
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
        text=True,
    )
    if not re.search(r'version "21[.]', version):
        raise ValueError("Use Java 21 for the pinned Jenkins controller")
    with httpx.Client(
        base_url=BASE, auth=(account["username"], account["password"]), trust_env=False, timeout=30
    ) as c:
        response = c.get(f"/computer/{NODE}/jenkins-agent.jnlp")
        response.raise_for_status()
        secret = agent_secret(response.text)
        response = c.get("/jnlpJars/agent.jar")
        response.raise_for_status()
        jar = root / "agent.jar"
        jar.write_bytes(response.content)
    secret_file = root / "agent-secret"
    secret_file.write_text(secret, encoding="ascii")
    args_list = [
        str(java),
        "-Xms64m",
        "-Xmx512m",
        "-jar",
        str(jar),
        "-url",
        BASE + "/",
        "-secret",
        "@" + str(secret_file),
        "-name",
        NODE,
        "-webSocket",
        "-workDir",
        str(root),
    ]
    with (root / "agent.stdout.log").open("ab") as out, (root / "agent.stderr.log").open("ab") as err:
        process = subprocess.Popen(
            args_list,
            env=clean_environment(dict(os.environ)),
            stdout=out,
            stderr=err,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    pid_file.write_text(str(process.pid), encoding="ascii")
    print(
        json.dumps(
            {
                "node": NODE,
                "pid": process.pid,
                "agent_jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
                "credentials_printed": False,
            }
        )
    )


if __name__ == "__main__":
    main()
