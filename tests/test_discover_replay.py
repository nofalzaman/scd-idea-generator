"""Discover replay transport fixtures, not human verdict or model acceptance evidence."""

import copy
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from jobs.replay_discover import replay_discover
from jobs.replay_validate import ReplayAction
from services.agentops.records import TraceRecord
from shared.application import TERMINAL
from tests.test_discover_workflow import setup


class RecordingStore:
    def __init__(self, backend, initial):
        self.backend, self.owner = backend, initial["user_id"]
        self.active = initial["run_id"]
        self.children = []

    def call(self, method, path, body=None, params=None):
        if method == "PUT" or method == "POST" and path.endswith("/events"):
            self.active = path.split("/")[2]
        result = self.backend.call(method, path, body, params)
        if (
            method == "POST"
            and path == "/runs"
            and result["run_id"] not in {child["run_id"] for child in self.children}
        ):
            self.children.append(copy.deepcopy(result))
        return result


class RecordingService:
    def __init__(self, backend, tool, store, records):
        self.backend, self.tool, self.store, self.records = backend, tool, store, records

    def call(self, method, path, body=None, params=None):
        output, error = None, None
        try:
            output = self.backend.call(method, path, body, params)
            return output
        except HTTPException as failure:
            error = {504: "timeout", 503: "unavailable", 422: "rejected"}.get(
                failure.status_code, "exception"
            )
            raise
        finally:
            self.records.append(
                TraceRecord(
                    user_id=self.store.owner,
                    run_id=self.store.active,
                    step_id=len(self.records) + 1,
                    agent="fresh-private-transport-recorder",
                    kind="tool_call",
                    tool=self.tool,
                    input={"method": method, "path": path, "body": body, "params": params},
                    output=copy.deepcopy(output),
                    error=error,
                )
            )


def captured(tmp_path, mode):
    budget = 1 if mode in ("parent_decline", "expire", "child_decline") else 80000
    flow, parent, backend, ideas, agents = setup(tmp_path, budget=budget, empty=mode == "empty")
    original = ideas.call
    if mode in ("poisoned", "invalid_json", "two_children"):

        def changed(*args, **kwargs):
            if mode == "invalid_json":
                return "{malformed"
            result = original(*args, **kwargs)
            if mode == "poisoned":
                result["hypotheses"][0]["evidence_ids"] = ["invented-attribution"]
            else:
                second = copy.deepcopy(result["hypotheses"][0])
                second["idea"]["title"] += " second candidate"
                result["hypotheses"].append(second)
            return result

        ideas.call = changed
    if mode == "timeout":

        class Timeout:
            def call(self, *args, **kwargs):
                raise HTTPException(504, "Explicit fixture timeout")

        flow.validate.kb = Timeout()
    store = RecordingStore(backend, parent)
    records = []
    flow.store = flow.validate.store = store
    for name in ("kb", "validators", "verdict"):
        setattr(flow.validate, name, RecordingService(getattr(flow.validate, name), name, store, records))
    flow.ideation = RecordingService(flow.ideation, "ideation", store, records)
    initial = copy.deepcopy(parent)
    start = datetime.fromisoformat(parent["created_at"]) + timedelta(seconds=2)
    actions = []
    response = None
    for index in range(8):
        at = start + timedelta(minutes=16 if mode == "expire" and index else index)
        actions.append(ReplayAction(at=at, response=response))
        with (
            patch("services.orchestrator.discover.datetime", wraps=datetime) as p,
            patch("services.orchestrator.real.datetime", wraps=datetime) as c,
        ):
            p.now.return_value = c.now.return_value = at
            flow.execute(parent, response)
        parent = backend.call("GET", f"/runs/{parent['run_id']}", params={"user_id": parent["user_id"]})
        if parent["status"] in TERMINAL:
            break
        if parent["status"] == "WAITING_CLARIFICATION":
            response = {"target_customer": "Student maintainers", "estimated_hours": 20}
        else:
            response = {
                "approved": not (mode == "parent_decline" or mode == "child_decline" and store.children)
            }
    assert parent["status"] in TERMINAL
    fields = ("status", "result", "discovery", "error")
    expected = {"parent": {k: parent.get(k) for k in fields}, "children": {}}
    for child in store.children:
        value = backend.call("GET", f"/runs/{child['run_id']}", params={"user_id": parent["user_id"]})
        expected["children"][child["run_id"]] = {k: value.get(k) for k in fields}
    return initial, store.children, records, expected, budget, actions


@pytest.mark.parametrize(
    "mode",
    [
        "empty",
        "complete",
        "two_children",
        "parent_decline",
        "expire",
        "child_decline",
        "timeout",
        "poisoned",
        "invalid_json",
    ],
)
def test_discover_and_child_graph_replays_without_live_clients(tmp_path, monkeypatch, mode):
    initial, children, records, expected, budget, actions = captured(tmp_path, mode)

    def forbidden(*args, **kwargs):
        raise AssertionError("Discover replay attempted a live client")

    monkeypatch.setattr("httpx.Client", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("redis.Redis.from_url", forbidden)
    result = replay_discover(initial, children, records, expected, token_budget=budget, actions=actions)
    assert result["matches_expected"]
    assert result["actions_replayed"] == len(actions)
    if mode == "two_children":
        assert len(result["actual"]["children"]) == 2
    if mode == "child_decline":
        assert next(iter(result["actual"]["children"].values()))["status"] == "DECLINED"
    changed = copy.deepcopy(expected)
    changed["parent"]["status"] = "FAILED" if expected["parent"]["status"] == "SUCCEEDED" else "SUCCEEDED"
    assert not replay_discover(initial, children, records, changed, token_budget=budget, actions=actions)[
        "matches_expected"
    ]


@pytest.mark.parametrize("change", ["owner", "run", "request", "redacted", "secret", "missing", "extra"])
def test_discover_replay_rejects_changed_or_incomplete_calls(tmp_path, change):
    initial, children, records, expected, budget, actions = captured(tmp_path, "empty")
    rows = [r.model_copy(deep=True) for r in records]
    if change == "owner":
        rows[0].user_id = "another-owner"
    elif change == "run":
        rows[0].run_id = "run_" + "f" * 32
    elif change == "request":
        rows[0].input["path"] = "/different"
    elif change == "redacted":
        rows[0].redacted = True
    elif change == "secret":
        rows[0].input["authorization"] = "fixture-secret"
    elif change == "missing":
        rows.pop()
    else:
        rows.append(rows[-1].model_copy(update={"step_id": 9999}))
    with pytest.raises(ValueError):
        replay_discover(initial, children, rows, expected, token_budget=budget, actions=actions)


@pytest.mark.parametrize("change", ["profile", "request", "unused", "expected", "initial_owner"])
def test_discover_replay_rejects_inconsistent_child_capture(tmp_path, change):
    initial, children, records, expected, budget, actions = captured(tmp_path, "complete")
    if change == "profile":
        children[0]["input"]["profile"]["version"] += 1
    elif change == "request":
        children[0]["input"]["request_id"] = "changed-request"
    elif change == "expected":
        expected["children"] = {}
    elif change == "initial_owner":
        initial["user_id"] = "another-owner"
    else:
        extra = copy.deepcopy(children[0])
        extra["id"] = extra["run_id"] = "unused-run"
        extra["input"]["request_id"] = initial["run_id"] + "-candidate-1"
        children.append(extra)
    with pytest.raises(ValueError):
        replay_discover(initial, children, records, expected, token_budget=budget, actions=actions)
