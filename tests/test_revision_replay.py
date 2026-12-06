"""Recorded revision transport fixtures; no semantic or human acceptance claim."""

import copy
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from jobs.replay_revision import replay_revision
from jobs.replay_validate import ReplayAction
from services.orchestrator.challenge import ChallengeWorkflow
from shared.application import TERMINAL
from tests.test_challenge_workflow import Critic, revision
from tests.test_discover_replay import RecordingService, RecordingStore
from tests.test_real_validation import state, system


def capture(tmp_path, mode):
    flow, base, backend, kb, agents = system(tmp_path)
    flow.execute(base)
    base = state(backend, base)
    evaluation = backend.call(
        "GET", f"/runs/{base['run_id']}/evaluation", params={"user_id": base["user_id"]}
    )
    child = revision(backend, base)
    if mode == "whatif":
        child = backend.call(
            "POST",
            "/runs",
            {
                **base["input"],
                "idea_id": base["idea_id"],
                "request_id": "whatif-replay-case",
                "idea": {**base["input"]["idea"], "estimated_hours": 10},
                "origin": {"action": "whatif", "base_run_id": base["run_id"]},
            },
        )
    store = RecordingStore(backend, child)
    flow.store = store
    rows = []
    for name in ("kb", "validators", "verdict"):
        setattr(flow, name, RecordingService(getattr(flow, name), name, store, rows))
    critic = Critic(
        "contradicted" if mode == "defended" else "insufficient" if mode == "unverified" else "supported",
        mode == "invalid",
    )
    if mode == "timeout":

        def timeout(*args, **kwargs):
            raise HTTPException(504, "fixture timeout")

        critic.call = timeout
    if mode in ("decline", "expire", "approve"):
        flow.token_budget = 1
    worker = (
        flow if mode == "whatif" else ChallengeWorkflow(flow, RecordingService(critic, "critic", store, rows))
    )
    initial = copy.deepcopy(child)
    actions = []
    response = None
    start = datetime.fromisoformat(child["created_at"]) + timedelta(seconds=1)
    for index in range(3):
        at = start + timedelta(minutes=16 if mode == "expire" and index else index)
        actions.append(ReplayAction(at=at, response=response))
        with (
            patch("services.orchestrator.real.datetime", wraps=datetime) as v,
            patch("services.orchestrator.challenge.datetime", wraps=datetime) as c,
        ):
            v.now.return_value = c.now.return_value = at
            worker.execute(child, response)
        child = state(backend, child)
        if child["status"] in TERMINAL:
            break
        response = {"approved": mode != "decline"}
    assert child["status"] in TERMINAL
    expected = {k: child[k] for k in ("status", "result", "error")}
    expected["evaluation"] = (
        backend.call("GET", f"/runs/{child['run_id']}/evaluation", params={"user_id": child["user_id"]})
        if child["status"] == "SUCCEEDED"
        else None
    )
    return initial, base, evaluation, rows, expected, flow.token_budget, actions


@pytest.mark.parametrize(
    "mode",
    ["accepted", "defended", "unverified", "invalid", "timeout", "decline", "expire", "approve", "whatif"],
)
def test_revision_replays_actual_supervisor_without_live_clients(tmp_path, monkeypatch, mode):
    initial, base, evaluation, rows, expected, budget, actions = capture(tmp_path, mode)
    frozen = copy.deepcopy((base, evaluation))

    def forbidden(*args, **kwargs):
        raise AssertionError("Live client forbidden in revision replay")

    monkeypatch.setattr("httpx.Client", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    monkeypatch.setattr("redis.Redis.from_url", forbidden)
    result = replay_revision(initial, base, evaluation, rows, expected, token_budget=budget, actions=actions)
    assert result["matches_expected"]
    assert (base, evaluation) == frozen
    if mode in ("accepted", "defended", "unverified", "invalid"):
        assert result["actual"]["evaluation"]["challenge"]["status"] == (
            "unverified" if mode == "invalid" else mode
        )
    changed = copy.deepcopy(expected)
    changed["error"] = "changed recorded outcome"
    assert not replay_revision(
        initial, base, evaluation, rows, changed, token_budget=budget, actions=actions
    )["matches_expected"]


@pytest.mark.parametrize(
    "change",
    [
        "owner",
        "base_id",
        "version",
        "profile",
        "evidence",
        "evaluation",
        "request",
        "missing",
        "extra",
        "secret",
    ],
)
def test_revision_rejects_inconsistent_or_incomplete_capture(tmp_path, change):
    initial, base, evaluation, rows, expected, budget, actions = capture(tmp_path, "accepted")
    if change == "owner":
        base["user_id"] = "other"
    elif change == "base_id":
        initial["input"]["origin"]["base_run_id"] = "run_" + "f" * 32
    elif change == "version":
        initial["version"] = base["version"]
    elif change == "profile":
        initial["input"]["profile"]["version"] += 1
    elif change == "evidence":
        initial["input"]["origin"]["challenge"]["evidence_ids"] = ["unknown"]
    elif change == "evaluation":
        evaluation["input"]["run_id"] = "run_" + "f" * 32
    elif change == "request":
        rows[0].input["path"] = "/changed"
    elif change == "missing":
        rows.pop()
    elif change == "extra":
        rows.append(rows[-1].model_copy(update={"step_id": 9999}))
    else:
        rows[0].output["authorization"] = "fixture-secret"
    with pytest.raises(ValueError):
        replay_revision(initial, base, evaluation, rows, expected, token_budget=budget, actions=actions)
