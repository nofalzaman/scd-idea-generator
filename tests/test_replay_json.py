import pytest

from services.agentops.cache_replay import CacheOperation, CacheRecording, RecordedCache
from services.agentops.records import TraceRecord
from services.agentops.replay import RecordedService, same_json


def test_canonical_json_preserves_types_text_and_list_order():
    assert not same_json({"value": True}, {"value": 1})
    assert not same_json({"value": 1}, {"value": 1.0})
    assert not same_json({"value": " text "}, {"value": "text"})
    assert not same_json([1, 2], [2, 1])
    assert same_json({"a": 1, "b": 2}, {"b": 2, "a": 1})
    assert not same_json({"value": float("nan")}, {"value": float("nan")})


def test_recorded_request_cannot_replace_number_with_boolean():
    row = TraceRecord(
        user_id="owner",
        run_id="run_" + "a" * 32,
        step_id=1,
        agent="kb",
        kind="tool_call",
        tool="kb",
        input={"method": "POST", "path": "/search", "body": {"limit": 1}, "params": None},
        output={},
    )
    with pytest.raises(ValueError, match="mismatched"):
        RecordedService([row], "kb").call("POST", "/search", {"limit": True})


def test_cache_write_cannot_replace_observed_numeric_type():
    cache = RecordedCache(
        CacheRecording(
            user_id="owner",
            run_id="run_" + "a" * 32,
            identities=[],
            operations=[
                CacheOperation(
                    method="put", key="idea-validator:retrieval:" + "a" * 64, value={"count": 1}, ttl=300
                )
            ],
        )
    )
    with pytest.raises(ValueError, match="Mismatched"):
        cache.put("idea-validator:retrieval:" + "a" * 64, {"count": True}, 300)
    with pytest.raises(ValueError, match="mismatched"):
        cache.assert_consumed()
