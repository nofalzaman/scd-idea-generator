"""Generate local secrets without printing them or overwriting an existing configuration."""

import argparse
import json
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load() -> dict[str, str]:
    path = ROOT / ".env"
    if not path.exists():
        values = {
            "SERVICE_TOKEN": secrets.token_urlsafe(36),
            "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
            "REDIS_PASSWORD": secrets.token_urlsafe(24),
            "COMPOSE_PROJECT_NAME": "scd-idea-generator",
            "WORKFLOW_MODE": "fixture",
            "COOKIE_SECURE": "false",
        }
        path.write_text("\n".join(f"{key}={value}" for key, value in values.items()) + "\n", encoding="utf-8")
        print("Generated ignored .env; secret values are not displayed")
    values = dict(
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    if any(len(values.get(k, "")) < 24 for k in ("SERVICE_TOKEN", "POSTGRES_PASSWORD", "REDIS_PASSWORD")):
        raise SystemExit("Existing .env contains missing/short secrets; fix it locally, do not paste values")
    return values


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", help="Explicit Kubernetes context; omitted means create .env only")
    args = parser.parse_args()
    values = load()
    if not args.context:
        return
    command = ["kubectl", "--context", args.context]
    namespace = {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "idea-validator"}}
    subprocess.run([*command, "apply", "-f", "-"], input=json.dumps(namespace), text=True, check=True)
    data = {
        "SERVICE_TOKEN": values["SERVICE_TOKEN"],
        "POSTGRES_PASSWORD": values["POSTGRES_PASSWORD"],
        "REDIS_PASSWORD": values["REDIS_PASSWORD"],
        "DATABASE_URL": f"postgresql+psycopg://idea:{values['POSTGRES_PASSWORD']}@postgres:5432/ideas",
        "REDIS_URL": f"redis://:{values['REDIS_PASSWORD']}@redis:6379/0",
    }
    # Secrets travel only over stdin; do not expose them as command-line flags or committed YAML.
    secret = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": "idea-secrets", "namespace": "idea-validator"},
        "type": "Opaque",
        "stringData": data,
    }
    subprocess.run([*command, "apply", "-f", "-"], input=json.dumps(secret), text=True, check=True)
    print("Applied namespace-scoped secrets; no secret values written to evidence")


if __name__ == "__main__":
    main()
