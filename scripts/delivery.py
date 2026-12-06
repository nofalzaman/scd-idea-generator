"""SHA-bound laptop delivery. No credentials are accepted as command arguments."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from scripts.build_images import ROOT, modules

CONTEXT = "scd-idea-generator"
NAMESPACE = "idea-validator"


def output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, encoding="utf-8").strip()


def checked(args: list[str]) -> None:
    subprocess.run(args, cwd=ROOT, check=True)


def source_sha() -> str:
    if output(["git", "status", "--porcelain"]):
        raise ValueError("Refuse delivery from a dirty source tree")
    sha = output(["git", "rev-parse", "HEAD"])
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("A full commit SHA is required")
    return sha


def image_name(namespace: str, module: str, sha: str) -> str:
    if not re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", namespace):
        raise ValueError("Use a Docker Hub namespace, not a URL or shell expression")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", module) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid module or commit SHA")
    return f"{namespace}/scd-idea-generator-{module}:{sha}"


def require_main(sha: str) -> None:
    if sha != source_sha():
        raise ValueError("Source changed after delivery planning")
    remote = output(["git", "ls-remote", "origin", "refs/heads/main"]).split()
    if len(remote) != 2 or remote[0] != sha or remote[1] != "refs/heads/main":
        raise ValueError("Deployment requires the exact current origin/main commit")


def plan(namespace: str) -> dict[str, Any]:
    sha = source_sha()
    return {
        "sha": sha,
        "namespace": namespace,
        "context": CONTEXT,
        "modules": [
            {
                "name": name,
                "dockerfile": path.relative_to(ROOT).as_posix(),
                "image": image_name(namespace, name, sha),
            }
            for name, path in modules()
        ],
    }


def validate_plan(value: dict[str, Any]) -> None:
    expected = plan(value["namespace"])
    if value != expected:
        raise ValueError("Saved delivery plan differs from current committed source/modules")


def verify_image(image: str, sha: str) -> dict[str, str]:
    info = json.loads(output(["docker", "image", "inspect", image]))[0]
    if info.get("Config", {}).get("Labels", {}).get("org.opencontainers.image.revision") != sha:
        raise ValueError("Local image revision does not match the planned commit")
    return {"image": image, "local_image_id": info["Id"], "source_sha": sha}


def scan_training_image(image: str, sha: str) -> None:
    verify_image(image, sha)
    checked(
        [
            "docker",
            "run",
            "--rm",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=1536m",
            "--cpus=1",
            "-v",
            "/var/run/docker.sock:/var/run/docker.sock:ro",
            "-v",
            "scd-trivy-cache:/root/.cache/",
            "aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36",
            "image",
            "--scanners",
            "vuln",
            "--severity",
            "CRITICAL",
            "--exit-code",
            "1",
            "--timeout",
            "15m",
            "--db-repository",
            "ghcr.io/aquasecurity/trivy-db:2",
            "--db-repository",
            "public.ecr.aws/aquasecurity/trivy-db:2",
            "--db-repository",
            "mirror.gcr.io/aquasec/trivy-db:2",
            image,
        ]
    )


def build(value: dict[str, Any]) -> list[dict[str, str]]:
    validate_plan(value)
    result = []
    for module in value["modules"]:
        if source_sha() != value["sha"]:
            raise ValueError("Source changed during build")
        checked(
            [
                "docker",
                "build",
                "--file",
                module["dockerfile"],
                "--build-arg",
                "VCS_REF=" + value["sha"],
                "--tag",
                module["image"],
                ".",
            ]
        )
        if module["name"] == "finetune":
            scan_training_image(module["image"], value["sha"])
        result.append(verify_image(module["image"], value["sha"]))
    return result


def publish(value: dict[str, Any]) -> None:
    validate_plan(value)
    for module in value["modules"]:
        verify_image(module["image"], value["sha"])
        checked(["docker", "push", module["image"]])


def rendered(value: dict[str, Any]) -> str:
    validate_plan(value)
    raw = output(["kubectl", "kustomize", str(ROOT)])
    for module in value["modules"]:
        raw = raw.replace("scd/" + module["name"] + ":COMMIT_SHA", module["image"])
    if "COMMIT_SHA" in raw:
        raise ValueError("An image placeholder was not replaced")
    return raw + "\n"


def kube(*args: str) -> list[str]:
    return ["kubectl", "--context", CONTEXT, "-n", NAMESPACE, *args]


def deploy(value: dict[str, Any], destination: Path) -> None:
    validate_plan(value)
    require_main(value["sha"])
    # Require existing local secrets; do not read, recreate or archive their values.
    checked(kube("get", "secret", "idea-secrets", "-o", "name"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rendered(value), encoding="utf-8")
    checked(["kubectl", "--context", CONTEXT, "apply", "--dry-run=server", "-f", str(destination)])
    checked(["kubectl", "--context", CONTEXT, "apply", "-f", str(destination)])
    names = json.loads(output(kube("get", "deployments", "-o", "json")))["items"]
    for item in names:
        checked(kube("rollout", "status", "deployment/" + item["metadata"]["name"], "--timeout=240s"))


def verify_deployments(value: dict[str, Any], deployments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    expected = {
        row["name"]: row["image"] for row in value["modules"] if row["dockerfile"].startswith("services/")
    }
    seen = set()
    results = []
    for item in deployments:
        name = item["metadata"]["name"]
        if name not in expected:
            continue
        seen.add(name)
        containers = item["spec"]["template"]["spec"]["containers"]
        if not any(c["name"] == name and c["image"] == expected[name] for c in containers):
            raise ValueError("Deployment image differs from the planned SHA: " + name)
        status = item.get("status", {})
        replicas = item["spec"].get("replicas", 1)
        if (
            replicas < 1
            or status.get("observedGeneration", 0) < item["metadata"]["generation"]
            or any(
                status.get(key, 0) != replicas
                for key in ("replicas", "updatedReplicas", "readyReplicas", "availableReplicas")
            )
        ):
            raise ValueError("Deployment is not fully available at the planned revision: " + name)
        results.append({"module": name, "image": expected[name], "ready_replicas": replicas})
    if seen != expected.keys():
        raise ValueError("A required deployment is absent")
    return results


def smoke(value: dict[str, Any]) -> dict[str, Any]:
    validate_plan(value)
    require_main(value["sha"])
    deployments = json.loads(output(kube("get", "deployments", "-o", "json")))["items"]
    verified = verify_deployments(value, deployments)
    code = (
        "import json,urllib.request; "
        "r=urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=30); "
        "assert r.status==200; "
        "v=json.load(urllib.request.urlopen('http://127.0.0.1:8000/capabilities',timeout=30)); "
        "assert v['mode']=='real'; print(json.dumps(v))"
    )
    capabilities = json.loads(output(kube("exec", "deployment/gateway", "--", "python", "-c", code)))
    return {
        "sha": value["sha"],
        "context": CONTEXT,
        "deployments": verified,
        "gateway_capabilities": capabilities,
        "pass": True,
        "scope": "Deployed SHA/readiness smoke, not model accuracy or full U1-U10 acceptance",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["plan", "authorize", "build", "publish", "render", "deploy", "smoke"]
    )
    parser.add_argument("--namespace", default="nofalz")
    parser.add_argument("--plan", type=Path, default=Path("outputs/delivery/plan.json"))
    args = parser.parse_args()
    if args.action == "plan":
        value = plan(args.namespace)
        args.plan.parent.mkdir(parents=True, exist_ok=True)
        args.plan.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    else:
        value = json.loads(args.plan.read_text(encoding="utf-8"))
        validate_plan(value)
        if args.action == "authorize":
            require_main(value["sha"])
        elif args.action == "build":
            result = build(value)
            args.plan.with_name("build.json").write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8"
            )
        elif args.action == "publish":
            publish(value)
        elif args.action == "render":
            args.plan.with_name("rendered.yaml").write_text(rendered(value), encoding="utf-8")
        elif args.action == "deploy":
            deploy(value, args.plan.with_name("deployed.yaml"))
        elif args.action == "smoke":
            report = smoke(value)
            args.plan.with_name("smoke.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
    print(json.dumps({"action": args.action, "sha": value["sha"], "pass": True}), flush=True)


if __name__ == "__main__":
    main()
