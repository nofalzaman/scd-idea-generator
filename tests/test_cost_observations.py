import pytest

from services.orchestrator.real import ValidateWorkflow
from services.validators.api import Validators
from shared.costs import observed_cost
from shared.scoring import ScoreReply, abstain
from tests.test_real_validation import request


@pytest.mark.parametrize(
    "value",
    [
        {"cost_usd": 0},
        {"cost_usd": 4, "cost_measured": False},
        {"cost_usd": float("nan"), "cost_measured": True},
        {"cost_usd": -1, "cost_measured": True},
        {"cost_usd": True, "cost_measured": True},
    ],
)
def test_missing_or_invalid_cost_observation_does_not_become_free(value):
    assert observed_cost(value) is None


class Scorer:
    def __init__(self, unknown_role):
        self.unknown_role = unknown_role

    def call(self, method, path, body=None, params=None):
        value = request().model_copy(update={"role": body["role"]})
        return ScoreReply(
            scores=abstain(value, "Cost transport fixture"),
            attempts=1,
            cost_usd=0.02,
            cost_measured=value.role != self.unknown_role,
        ).model_dump(mode="json")


def test_validator_total_requires_all_four_cost_measurements():
    unknown = Validators(Scorer("risk")).execute(request())
    assert unknown["cost_usd"] is None and not unknown["cost_measured"]
    known = Validators(Scorer(None)).execute(request())
    assert known["cost_usd"] == pytest.approx(0.08) and known["cost_measured"]
    assert observed_cost({"cost_usd": 0, "cost_measured": True}) == 0


class Store:
    def __init__(self):
        self.rows = []

    def call(self, method, path, body=None, params=None):
        self.rows.append(body)
        return {"sequence": len(self.rows)}


def test_spend_event_ignores_legacy_default_but_preserves_explicit_no_call_zero():
    store = Store()
    flow = ValidateWorkflow(store, store, store, store)
    run = {"user_id": "user-a", "run_id": "run_" + "a" * 32}
    flow.event(run, "spend", "supervisor", "Usage", {"cost_usd": 0})
    assert store.rows[-1]["data"] == {"cost_usd": None, "cost_measured": False}
    flow.event(run, "spend", "supervisor", "Cache", {"cost_usd": 0, "cost_measured": True})
    assert store.rows[-1]["data"] == {"cost_usd": 0, "cost_measured": True}


def test_trace_only_records_cost_when_coverage_is_explicit():
    class Target:
        def __init__(self, measured):
            self.measured = measured

        def call(self, *args, **kwargs):
            return {"cost_usd": 0.04, "cost_measured": self.measured}

    for measured in (False, True):
        store, sink = Store(), Store()
        flow = ValidateWorkflow(store, store, store, store, trace_sink=sink)
        flow.recorded_call(
            {"user_id": "user-a", "run_id": "run_" + "a" * 32}, Target(measured), "kb", "/search", {}
        )
        assert sink.rows[-1].get("cost_usd") == (0.04 if measured else None)


def test_hosted_model_attempt_is_not_labelled_as_ollama_in_trace():
    class Target:
        def call(self, *args, **kwargs):
            return {
                "agents": {
                    "demand": {
                        "call_history": [
                            {
                                "provider": "gemini",
                                "model": "gemini-fixture",
                                "prompt_version": "fixture",
                                "attempt": 1,
                                "messages": [],
                                "parameters": {},
                                "response_format": {},
                                "raw_response": "{}",
                                "error": None,
                                "latency_ms": 1,
                            }
                        ]
                    }
                }
            }

    store, sink = Store(), Store()
    flow = ValidateWorkflow(store, store, store, store, trace_sink=sink)
    flow.recorded_call(
        {"user_id": "user-a", "run_id": "run_" + "a" * 32}, Target(), "validators", "/validate", {}
    )
    attempt = next(row for row in sink.rows if row["kind"] == "llm_call")
    assert attempt["tool"] == "gemini" and attempt["model"] == "gemini-fixture"
