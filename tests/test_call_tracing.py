import pytest
from fastapi import HTTPException

from services.orchestrator.real import ValidateWorkflow


class Store:
    def call(self, *args):
        return {"sequence": 7}


class Service:
    def __init__(self, error=None):
        self.error = error
        self.rows = []

    def call(self, method, path, body=None, params=None):
        if self.error:
            raise HTTPException(self.error, "fixture error")
        self.rows.append(body)
        return {"evidence": []}


def test_recorded_call_preserves_response_and_replay_request():
    sink = Service()
    target = Service()
    flow = ValidateWorkflow(Store(), target, target, target, trace_sink=sink)
    run = {"user_id": "user-a", "run_id": "run_" + "a" * 32}
    assert flow.recorded_call(run, target, "kb", "/search", {"query": "tools"}) == {"evidence": []}
    row = sink.rows[0]
    assert row["step_id"] == 7 and row["latency_ms"] >= 0
    assert row["input"] == {"method": "POST", "path": "/search", "body": {"query": "tools"}, "params": None}


def test_trace_outage_preserves_call_result_and_original_timeout():
    target = Service()
    flow = ValidateWorkflow(Store(), target, target, target, trace_sink=Service(503))
    run = {"user_id": "user-a", "run_id": "run_" + "a" * 32}
    assert flow.recorded_call(run, target, "kb", "/search", {}) == {"evidence": []}
    with pytest.raises(HTTPException) as error:
        flow.recorded_call(run, Service(504), "kb", "/search", {})
    assert error.value.status_code == 504
