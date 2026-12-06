"""Administer only the isolated loopback Jenkins instance; never print its credential."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:18080"
PIPELINES = ("Jenkinsfile", "Jenkinsfile.nightly", "infra/jenkins/Jenkinsfile.agent-smoke")


def job_xml(branch: str, script: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9/_.-]+", branch) or script not in PIPELINES:
        raise ValueError("Invalid branch or pipeline file")
    root = ET.Element("flow-definition", {"plugin": "workflow-job"})
    ET.SubElement(root, "description").text = "Local SCD project pipeline on Nofal's laptop."
    ET.SubElement(root, "keepDependencies").text = "false"
    properties = ET.SubElement(root, "properties")
    parameters = ET.SubElement(
        ET.SubElement(properties, "hudson.model.ParametersDefinitionProperty"), "parameterDefinitions"
    )
    for name, default, kind in (
        ("REGISTRY_NAMESPACE", "nofalz", "String"),
        ("PUBLISH_IMAGES", "false", "Boolean"),
        ("DEPLOY_MAIN", "false", "Boolean"),
    ):
        definition = ET.SubElement(parameters, "hudson.model." + kind + "ParameterDefinition")
        ET.SubElement(definition, "name").text = name
        ET.SubElement(definition, "defaultValue").text = default
    definition = ET.SubElement(
        root,
        "definition",
        {"class": "org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition", "plugin": "workflow-cps"},
    )
    scm = ET.SubElement(definition, "scm", {"class": "hudson.plugins.git.GitSCM", "plugin": "git"})
    ET.SubElement(scm, "configVersion").text = "2"
    remote = ET.SubElement(ET.SubElement(scm, "userRemoteConfigs"), "hudson.plugins.git.UserRemoteConfig")
    ET.SubElement(remote, "url").text = "https://github.com/nofalzaman/scd-idea-generator.git"
    spec = ET.SubElement(ET.SubElement(scm, "branches"), "hudson.plugins.git.BranchSpec")
    ET.SubElement(spec, "name").text = "*/" + branch
    ET.SubElement(scm, "doGenerateSubmoduleConfigurations").text = "false"
    ET.SubElement(scm, "submoduleCfg", {"class": "empty-list"})
    ET.SubElement(scm, "extensions")
    ET.SubElement(definition, "scriptPath").text = script
    ET.SubElement(definition, "lightweight").text = "true"
    ET.SubElement(root, "disabled").text = "false"
    return ET.tostring(root, encoding="unicode")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["lint", "configure", "build", "status"])
    parser.add_argument("--runtime", type=Path, default=Path("outputs/jenkins-runtime"))
    parser.add_argument("--job", default="scd-delivery")
    parser.add_argument("--branch", default="dev")
    parser.add_argument("--pipeline", choices=PIPELINES, default="Jenkinsfile")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--deploy", action="store_true")
    parser.add_argument("--build-number", type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"scd-[a-z0-9-]+", args.job):
        raise ValueError("Only SCD-prefixed local jobs are managed")
    account = json.loads((args.runtime / "home/local-account.json").read_text(encoding="utf-8"))
    with httpx.Client(
        base_url=BASE,
        auth=(account["username"], account["password"]),
        timeout=60,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        crumb = client.get("/crumbIssuer/api/json")
        crumb.raise_for_status()
        value = crumb.json()
        client.headers[value["crumbRequestField"]] = value["crumb"]
        if args.action == "lint":
            response = client.post(
                "/pipeline-model-converter/validate",
                data={"jenkinsfile": Path(args.pipeline).read_text(encoding="utf-8")},
            )
            response.raise_for_status()
            print(response.text.strip())
            if "Jenkinsfile successfully validated" not in response.text:
                raise SystemExit(2)
        elif args.action == "configure":
            existing = client.get(f"/job/{args.job}/api/json")
            if existing.status_code not in (200, 404):
                existing.raise_for_status()
            path = f"/job/{args.job}/config.xml" if existing.status_code == 200 else "/createItem"
            response = client.post(
                path,
                params={"name": args.job} if existing.status_code == 404 else None,
                content=job_xml(args.branch, args.pipeline),
                headers={"Content-Type": "application/xml"},
            )
            response.raise_for_status()
            print(
                json.dumps(
                    {"job": args.job, "branch": args.branch, "pipeline": args.pipeline, "configured": True}
                )
            )
        elif args.action == "build":
            response = client.post(
                f"/job/{args.job}/buildWithParameters",
                params={
                    "REGISTRY_NAMESPACE": "nofalz",
                    "PUBLISH_IMAGES": str(args.publish).lower(),
                    "DEPLOY_MAIN": str(args.deploy).lower(),
                },
            )
            response.raise_for_status()
            print(json.dumps({"queue_url": response.headers.get("Location"), "job": args.job}))
        else:
            path = (
                f"/job/{args.job}/{args.build_number}/api/json"
                if args.build_number
                else f"/job/{args.job}/lastBuild/api/json"
            )
            response = client.get(path, params={"tree": "number,result,building,url,duration,queueId"})
            response.raise_for_status()
            print(json.dumps(response.json()))


if __name__ == "__main__":
    main()
