from types import SimpleNamespace

from services.gateway.limits import Limiter


def test_limit_resets_only_when_the_minute_changes(monkeypatch):
    now = [1259.999]
    monkeypatch.setattr("services.gateway.limits.time", SimpleNamespace(time=lambda: now[0]))
    limiter = Limiter(None)
    assert limiter.allow("same-ip-auth", 2)
    assert limiter.allow("same-ip-auth", 2)
    assert not limiter.allow("same-ip-auth", 2)
    now[0] = 1260.0
    assert limiter.allow("same-ip-auth", 2)
    assert limiter.allow("same-ip-auth", 2)
    assert not limiter.allow("same-ip-auth", 2)
