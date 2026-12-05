from fastapi import HTTPException

from services.validators.api import Validators
from shared.scoring import ScoreReply, abstain
from tests.test_real_validation import request

CAPACITY = 'Local scoring capacity reached; retry this run later'


def test_capacity_denial_retries_before_generation_and_returns_valid_reply(monkeypatch):
    waits = []
    monkeypatch.setattr('services.validators.api.time.sleep', waits.append)
    value = request()

    class Scorer:
        calls = 0

        def call(self, *args):
            self.calls += 1
            if self.calls < 3:
                raise HTTPException(429, CAPACITY)
            return ScoreReply(scores=abstain(value, 'No supported claim'), attempts=1).model_dump()

    scorer = Scorer()
    reply = Validators(scorer).one(value)
    assert reply.error is None and reply.attempts == 1
    assert scorer.calls == 3 and waits == [2, 4]


def test_capacity_retry_is_bounded_and_other_failures_are_never_retried(monkeypatch):
    waits = []
    monkeypatch.setattr('services.validators.api.time.sleep', waits.append)

    class Scorer:
        def __init__(self, status, detail):
            self.calls, self.status, self.detail = 0, status, detail

        def call(self, *args):
            self.calls += 1
            raise HTTPException(self.status, self.detail)

    scorer = Scorer(429, CAPACITY)
    assert Validators(scorer).one(request()).error is not None
    assert scorer.calls == 5 and waits == [2, 4, 8, 16]
    for status, detail in [(429, 'Provider quota'), (502, 'Timeout'), (503, CAPACITY)]:
        waits.clear()
        scorer = Scorer(status, detail)
        assert Validators(scorer).one(request()).error is not None
        assert scorer.calls == 1 and not waits
