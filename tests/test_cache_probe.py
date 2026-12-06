"""Probe guards reject unsafe destinations before any secret or service access."""

import sys

import pytest

from scripts import cache_replay_probe, discover_replay_probe, revision_replay_probe


@pytest.mark.parametrize("probe", [cache_replay_probe, discover_replay_probe, revision_replay_probe])
def test_probe_refuses_non_output_destination_before_external_commands(tmp_path, monkeypatch, probe):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/cache_replay_probe.py"))
    monkeypatch.setattr(sys, "argv", ["probe", "--out", str(tmp_path / "outside")])

    def forbidden(*args, **kwargs):
        raise AssertionError("External access before path validation")

    monkeypatch.setattr(probe.subprocess, "check_output", forbidden)
    monkeypatch.setattr(probe.httpx, "Client", forbidden)
    with pytest.raises(ValueError, match="ignored outputs"):
        probe.main()


@pytest.mark.parametrize("probe", [cache_replay_probe, discover_replay_probe, revision_replay_probe])
def test_probe_refuses_existing_output_before_reading_secret(tmp_path, monkeypatch, probe):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(probe, "__file__", str(tmp_path / "scripts/cache_replay_probe.py"))
    destination = tmp_path / "outputs/existing"
    destination.mkdir(parents=True)
    monkeypatch.setattr(sys, "argv", ["probe", "--out", str(destination)])
    commands = []

    def only_source_check(args, **kwargs):
        commands.append(args)
        assert args[:3] == ["git", "status", "--porcelain"]
        return ""

    def forbidden(*args, **kwargs):
        raise AssertionError("Service access before output validation")

    monkeypatch.setattr(probe.subprocess, "check_output", only_source_check)
    monkeypatch.setattr(probe.httpx, "Client", forbidden)
    with pytest.raises(FileExistsError):
        probe.main()
    assert len(commands) == 1
