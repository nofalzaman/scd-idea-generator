import copy

import pytest
from fastapi import HTTPException

from jobs.replay_validate import replay
from services.agentops.records import TraceRecord
from tests.test_real_validation import state, system


class Sink:
    def __init__(self):
        self.rows = []

    def call(self, method, path, body=None, params=None):
        self.rows.append(TraceRecord.model_validate(body))
        return body


class Timeout:
    def call(self, *args, **kwargs):
        raise HTTPException(504, "fixture timeout")


class InvalidJSON:
    def call(self, *args, **kwargs):
        return "{invalid JSON"


@pytest.mark.parametrize("failure", [None, "timeout", "empty", "invalid_json"])
def test_supervisor_reexecutes_offline_and_preserves_terminal_result(tmp_path, monkeypatch, failure):
    flow, run, store, _, _ = system(tmp_path)
    sink = Sink()
    flow.trace_sink = sink
    if failure == "timeout":
        flow.kb = Timeout()
    if failure == "empty":
        flow.kb.evidence = []
    if failure == "invalid_json":
        flow.validators = InvalidJSON()
    initial = copy.deepcopy(run)
    flow.execute(run)
    terminal = state(store, run)
    expected = {key: terminal.get(key) for key in ("status", "result", "error")}

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline replay constructed a live client")

    monkeypatch.setattr("httpx.Client", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    value = replay(initial, sink.rows, expected)
    assert value["matches_expected"]
    assert value["actual"]["status"] == ("FAILED" if failure in ("timeout", "invalid_json") else "SUCCEEDED")
    assert value["dependency_calls"]["kb"] == 1
    changed = {**expected, "status": "FAILED" if expected["status"] == "SUCCEEDED" else "SUCCEEDED"}
    assert not replay(initial, sink.rows, changed)["matches_expected"]
    mismatch = [r.model_copy(deep=True) for r in sink.rows]
    next(r for r in mismatch if r.tool == "kb").input["path"] = "/different"
    with pytest.raises(ValueError, match="mismatched"):
        replay(initial, mismatch, expected)
    redacted = [r.model_copy(update={"redacted": True}) for r in sink.rows]
    with pytest.raises(ValueError, match="Redacted"):
        replay(initial, redacted, expected)


def test_supervisor_replay_rejects_other_owners_and_continuations(tmp_path):
    _, run, _, _, _ = system(tmp_path)
    with pytest.raises(ValueError, match="fresh"):
        replay({**run, "status": "RUNNING"}, [], {})
    row = TraceRecord(
        user_id="another-user", run_id=run["run_id"], step_id=1, agent="kb", kind="tool_call", tool="kb"
    )
    with pytest.raises(ValueError, match="owners"):
        replay(run, [row], {})
