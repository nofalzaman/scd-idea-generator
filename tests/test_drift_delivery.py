"""No cluster/model calls: delivery regressions use synthetic fixtures."""

import json
from pathlib import Path

import httpx
import pytest
import yaml

from jobs.ingestion import run
from jobs.ingestion_drift import persist_report
from tests.test_ingestion_drift import NOW, card


def test_persisted_reports_keep_policy_and_missing_measurement_status(tmp_path):
    baseline = tmp_path / "baseline.jsonl"
    baseline.write_text(card().model_dump_json() + "\n", encoding="utf-8")
    result = persist_report(
        [card()], baseline, Path("config/ingestion-drift-v1.json"), tmp_path / "reports", NOW, "a" * 64
    )
    stored = json.loads((tmp_path / "reports" / result["report_file"]).read_text())
    assert stored["input_sha256"]["candidate"] == "a" * 64
    assert stored["policy"]["version"] == "ingestion-drift@v1"
    assert stored["verdict_distribution"]["status"] == "not_measured"


@pytest.mark.parametrize("passing", [True, False])
def test_ingestion_persists_drift_after_success_and_alert_is_nonzero(monkeypatch, capsys, passing):
    calls = []
    original = httpx.Client

    def handler(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json={"cards": [], "manifest": {"sha256": "a" * 64}})
        return httpx.Response(200, json={"cards": 1500, "sources": ["github", "hackernews", "ycombinator"]})

    monkeypatch.setenv("SERVICE_TOKEN", "fixture-private-token")
    monkeypatch.setenv("SCOUTS_URL", "http://scouts")
    monkeypatch.setenv("DRIFT_REPORT_DIR", "fixture-reports")
    monkeypatch.setattr(
        run.httpx, "Client", lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(run, "validate_snapshot", lambda *args: [card()])

    def persist(*args):
        assert calls == ["GET", "POST"]
        return {"pass": passing, "alerts": [] if passing else ["source_total_variation"]}

    monkeypatch.setattr(run, "persist_report", persist)
    if passing:
        run.main()
    else:
        with pytest.raises(SystemExit) as stopped:
            run.main()
        assert stopped.value.code == 2
    output = json.loads(capsys.readouterr().out)
    assert output["drift"]["pass"] == passing
    assert "fixture-private-token" not in json.dumps(output)


def test_scheduled_report_has_no_api_token_mount_and_no_external_egress():
    docs = list(yaml.safe_load_all(Path("k8s/drift.yaml").read_text()))
    cron = next(d for d in docs if d["kind"] == "CronJob")
    pod = cron["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["containers"][0]["securityContext"]["readOnlyRootFilesystem"]
    egress = next(d for d in docs if d["metadata"]["name"] == "drift-to-scouts-egress")
    assert egress["spec"]["egress"] == [
        {
            "to": [{"podSelector": {"matchLabels": {"app": "scouts"}}}],
            "ports": [{"protocol": "TCP", "port": 8000}],
        }
    ]
