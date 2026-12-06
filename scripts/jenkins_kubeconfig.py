"""Install only the SCD minikube credential in authenticated loopback Jenkins."""

import argparse
import ipaddress
import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from scripts.jenkins_local import BASE

CREDENTIAL_ID = "scd-kubeconfig"


def scoped_config() -> bytes:
    raw = subprocess.check_output(
        [
            "kubectl",
            "config",
            "view",
            "--context=scd-idea-generator",
            "--raw",
            "--minify",
            "--flatten",
            "-o",
            "json",
        ]
    )
    value = json.loads(raw)
    if len(value.get("contexts", [])) != 1 or value["contexts"][0]["name"] != "scd-idea-generator":
        raise ValueError("Exactly the project minikube context is required")
    if len(value.get("clusters", [])) != 1 or len(value.get("users", [])) != 1:
        raise ValueError("Refuse exporting unrelated cluster credentials")
    server = urlsplit(value["clusters"][0]["cluster"]["server"])
    if server.scheme != "https" or not server.hostname:
        raise ValueError("HTTPS project cluster endpoint required")
    try:
        local = ipaddress.ip_address(server.hostname).is_private
    except ValueError:
        local = server.hostname in {"localhost", "host.minikube.internal", "kubernetes.docker.internal"}
    if not local:
        raise ValueError("Refuse exporting a nonlocal cluster credential")
    value["current-context"] = "scd-idea-generator"
    return json.dumps(value).encode()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", type=Path, required=True)
    args = parser.parse_args()
    account = json.loads((args.runtime / "home/local-account.json").read_text(encoding="utf-8"))
    raw = scoped_config()
    with httpx.Client(
        base_url=BASE, auth=(account["username"], account["password"]), trust_env=False, timeout=30
    ) as c:
        crumb = c.get("/crumbIssuer/api/json")
        crumb.raise_for_status()
        value = crumb.json()
        c.headers[value["crumbRequestField"]] = value["crumb"]
        path = "/credentials/store/system/domain/_/"
        existing = c.get(path + "api/json?tree=credentials[id]")
        existing.raise_for_status()
        if any(r["id"] == CREDENTIAL_ID for r in existing.json().get("credentials", [])):
            raise ValueError("Credential already exists; verify before replacing")
        fields = {
            "": "0",
            "credentials": {
                "scope": "GLOBAL",
                "id": CREDENTIAL_ID,
                "description": "Only Nofal SCD minikube context; private deployment binding",
                "file": "file0",
                "$class": "org.jenkinsci.plugins.plaincredentials.impl.FileCredentialsImpl",
            },
        }
        response = c.post(
            path + "createCredentials",
            data={"json": json.dumps(fields)},
            files={"file0": ("scd-kubeconfig.json", raw, "application/json")},
        )
        if response.status_code not in (200, 201, 302):
            raise RuntimeError(f"Credential creation returned HTTP {response.status_code}; body withheld")
        check = c.get(path + "api/json?tree=credentials[id]")
        check.raise_for_status()
        if not any(r["id"] == CREDENTIAL_ID for r in check.json().get("credentials", [])):
            raise ValueError("Credential creation not confirmed")
    print(
        json.dumps(
            {
                "credential_id": CREDENTIAL_ID,
                "context": "scd-idea-generator",
                "created": True,
                "secret_values_printed": False,
            }
        )
    )


if __name__ == "__main__":
    main()
