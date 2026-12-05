"""Synthetic subprocess results exercise delivery safeguards, not model quality."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from jobs.evaluation.run import run_evaluation


def test_real_execution_is_required_and_existing_runs_are_not_overwritten(tmp_path, monkeypatch):
    calls = []

    def execute(args, check):
        calls.append(args)
        destination = Path(args[args.index("--out") + 1])
        destination.mkdir()
        kind = destination.name
        baseline = Path(f"docs/evidence/scoring/budget-refresh-20261205/{kind}-report.json")
        (destination / "report.json").write_text(baseline.read_text(), encoding="utf-8")

    monkeypatch.setattr(subprocess, "run", execute)
    result = run_evaluation(tmp_path, "fixture-run", "http://fixture:11434")
    assert len(calls) == 2 and result["regression_pass"]
    assert result["release_ready"] is False
    with pytest.raises(FileExistsError):
        run_evaluation(tmp_path, "fixture-run", "http://fixture:11434")


def test_execution_failure_is_preserved_without_inventing_other_results(tmp_path, monkeypatch):
    def fail(args, check):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        run_evaluation(tmp_path, "fixture-fail", "http://fixture:11434")
    result = json.loads((tmp_path / "fixture-fail/evaluation.json").read_text())
    assert result["status"] == "failed" and result["results"] == {}
    with pytest.raises(ValueError, match="Unsafe"):
        run_evaluation(tmp_path, "../escape", "http://fixture:11434")


def test_kubernetes_evaluation_has_only_private_model_egress_and_persisted_output():
    pvc, cron, policy = list(yaml.safe_load_all(Path("k8s/evaluation.yaml").read_text()))
    assert pvc["metadata"]["name"] == "evaluation-reports"
    assert cron["spec"]["suspend"] is True
    pod = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["containers"][0]["securityContext"]["readOnlyRootFilesystem"] is True
    assert policy["spec"]["ingress"] == []
    assert policy["spec"]["egress"] == [
        {"to": [{"ipBlock": {"cidr": "192.168.65.254/32"}}], "ports": [{"protocol": "TCP", "port": 11434}]}
    ]
