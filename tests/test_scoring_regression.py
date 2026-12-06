import copy
import json
from pathlib import Path

import pytest

from jobs.scoring_regression import regression


def baseline():
    return json.loads(Path("docs/evidence/scoring/local-lora/qwen-tuned-comparison.json").read_text())


def test_experimental_baseline_pass_does_not_authorize_release():
    report = baseline()
    result = regression(report, copy.deepcopy(report))
    assert result["pass"] and result["release_ready"] is False


def test_identity_changes_missing_rows_and_abstention_regressions_fail():
    report = baseline()
    candidate = copy.deepcopy(report)
    candidate["model_digest"] = "b" * 64
    with pytest.raises(ValueError, match="identity"):
        regression(report, candidate)
    candidate = copy.deepcopy(report)
    candidate["models"][report["model"]]["missing"] = 1
    with pytest.raises(ValueError, match="Incomplete"):
        regression(report, candidate)
    candidate = copy.deepcopy(report)
    candidate["models"][report["model"]]["correct_abstention_rate"] = 0
    assert regression(report, candidate)["pass"] is False
