import copy
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from jobs.replay_validate import ReplayAction, replay
from tests.test_real_validation import state, system
from tests.test_validate_replay import Sink


@pytest.mark.parametrize("decision", ["approve", "decline", "expire", "clarify"])
def test_recorded_decisions_replay_without_live_clients(tmp_path, monkeypatch, decision):
    flow, run, store, _, _ = system(tmp_path)
    if decision == "clarify":
        run = store.call(
            "POST",
            "/runs",
            {
                **run["input"],
                "idea": {
                    **run["input"]["idea"],
                    "target_customer": None,
                },
            },
        )
    else:
        flow.token_budget = 1
    initial = copy.deepcopy(run)
    start = datetime.fromisoformat(run["created_at"]) + timedelta(seconds=2)
    later = start + timedelta(minutes=16 if decision == "expire" else 1)
    response = (
        {"target_customer": "Student developers"}
        if decision == "clarify"
        else {
            "approved": decision != "decline",
        }
    )
    sink = Sink()
    flow.trace_sink = sink
    with patch("services.orchestrator.real.datetime", wraps=datetime) as clock:
        clock.now.return_value = start
        flow.execute(run)
        paused = state(store, run)
        assert paused["status"] == ("WAITING_CLARIFICATION" if decision == "clarify" else "WAITING_APPROVAL")
        clock.now.return_value = later
        flow.execute(paused, response)
    terminal = state(store, run)
    expected = {key: terminal.get(key) for key in ("status", "result", "error")}
    actions = [ReplayAction(at=start), ReplayAction(at=later, response=response)]

    def forbidden(*args, **kwargs):
        raise AssertionError("Decision replay attempted live access")

    monkeypatch.setattr("httpx.Client", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    result = replay(initial, sink.rows, expected, token_budget=flow.token_budget, actions=actions)
    assert result["matches_expected"] and result["actions_replayed"] == 2
    assert (
        result["actual"]["status"]
        == {
            "approve": "SUCCEEDED",
            "decline": "DECLINED",
            "expire": "TIMED_OUT",
            "clarify": "SUCCEEDED",
        }[decision]
    )
    with pytest.raises(ValueError, match="go backwards"):
        replay(
            initial,
            sink.rows,
            expected,
            token_budget=flow.token_budget,
            actions=[actions[1].model_copy(update={"response": None}), actions[0]],
        )
    with pytest.raises(ValueError, match="Extra decision"):
        replay(
            initial,
            sink.rows,
            expected,
            token_budget=flow.token_budget,
            actions=[*actions, ReplayAction(at=later + timedelta(seconds=1), response=response)],
        )


def test_recorded_action_times_must_be_timezone_aware():
    with pytest.raises(ValueError):
        ReplayAction(at=datetime(2026, 12, 4))


def test_trace_round_trip_preserves_exact_request_and_model_text():
    from services.agentops.records import TraceRecord

    value = TraceRecord(
        user_id="user-a",
        run_id="run_" + "a" * 32,
        step_id=1,
        agent="kb",
        kind="tool_call",
        tool="kb",
        input={"question": " query with trailing space ", "messages": [{"content": "\ntext\n"}]},
        output={"raw_response": "  {response}\n"},
    )
    restored = TraceRecord.model_validate_json(value.model_dump_json())
    assert restored.input == {
        "question": " query with trailing space ",
        "messages": [{"content": "\ntext\n"}],
    }
    assert restored.output == {"raw_response": "  {response}\n"}
