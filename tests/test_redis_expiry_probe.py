"""Guard diagnostic scope before Redis access; never delete a colliding key."""

import sys
from unittest.mock import Mock

import pytest

from scripts import decision_metrics_probe, redis_expiry_probe

probe = redis_expiry_probe


@pytest.mark.parametrize("probe", [redis_expiry_probe, decision_metrics_probe])
def test_probe_rejects_non_output_destination_before_commands(tmp_path, monkeypatch, probe):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/probe.py"))
    monkeypatch.setattr(sys, "argv", ["probe", "--out", str(tmp_path / "outside")])
    command = Mock(side_effect=AssertionError("External command before validation"))
    monkeypatch.setattr(probe, "run", command)
    with pytest.raises(ValueError, match="ignored outputs"):
        probe.main()
    command.assert_not_called()


@pytest.mark.parametrize("probe", [redis_expiry_probe, decision_metrics_probe])
def test_probe_preserves_existing_outputs_before_cluster_access(tmp_path, monkeypatch, probe):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/probe.py"))
    target = tmp_path / "outputs/existing"
    target.mkdir(parents=True)
    monkeypatch.setattr(sys, "argv", ["probe", "--out", str(target)])
    command = Mock(return_value="")
    monkeypatch.setattr(probe, "run", command)
    with pytest.raises(FileExistsError):
        probe.main()
    assert len(command.call_args_list) == 1
    assert command.call_args.args[0][:3] == ["git", "status", "--porcelain"]


def test_remote_refuses_foreign_redis_before_client_access(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://unrelated-host:6379/0")
    factory = Mock(side_effect=AssertionError("Unexpected Redis access"))
    monkeypatch.setattr("services.orchestrator.cache.RedisCache", factory)
    with pytest.raises(RuntimeError, match="Unexpected project Redis"):
        exec(probe.REMOTE, {})
    factory.assert_not_called()


def test_remote_never_deletes_a_colliding_preexisting_key(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    cache = Mock()
    cache.client.exists.return_value = 1
    monkeypatch.setattr("services.orchestrator.cache.RedisCache", Mock(return_value=cache))
    with pytest.raises(RuntimeError, match="collision"):
        exec(probe.REMOTE, {})
    cache.client.delete.assert_not_called()
    cache.put.assert_not_called()
    cache.client.close.assert_called_once()
