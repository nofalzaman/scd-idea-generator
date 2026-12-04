from pathlib import Path

import pytest
import yaml

from scripts.jenkins_agent import agent_secret, clean_environment


def test_native_agent_does_not_inherit_desktop_keys_or_git_overrides():
    env = {
        "PATH": "ordinary",
        "USERPROFILE": "profile",
        "GH_TOKEN": "private",
        "GEMINI_API_KEY": "private",
        "ANTHROPIC_API_KEY": "private",
        "AWS_SESSION_TOKEN": "private",
        "AZURE_CLIENT_SECRET": "private",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "private",
        "GIT_CONFIG_VALUE_0": "private",
    }
    assert clean_environment(env) == {"PATH": "ordinary", "USERPROFILE": "profile"}


def test_launch_descriptor_requires_exact_expected_agent_and_secret_shape():
    secret = "a" * 64
    xml = f"<jnlp><argument>{secret}</argument><argument>nofal-laptop</argument></jnlp>"
    assert agent_secret(xml) == secret
    with pytest.raises(ValueError, match="Unexpected"):
        agent_secret(xml.replace("nofal-laptop", "other-agent"))


def test_controller_is_pinned_loopback_and_has_no_host_docker_socket():
    controller = yaml.safe_load(Path("compose.jenkins.yaml").read_text())["services"]["controller"]
    assert "@sha256:" in controller["image"]
    assert controller["ports"] == ["127.0.0.1:18080:8080"]
    assert all("docker.sock" not in item for item in controller["volumes"])
    bootstrap = Path("infra/jenkins/controller-agent.groovy").read_text()
    security = Path("infra/jenkins/security.groovy").read_text()
    assert "setNumExecutors(0)" in bootstrap and "setAllowAnonymousRead(false)" in security
    assert security.index("setAuthorizationStrategy") < security.index("if (!accountFile.isFile())")


def test_minified_kubeconfig_export_rejects_other_contexts_or_remote_endpoints(monkeypatch):
    import json
    import subprocess

    from scripts.jenkins_kubeconfig import scoped_config

    value = {
        "contexts": [{"name": "scd-idea-generator"}],
        "clusters": [{"cluster": {"server": "https://127.0.0.1:6443"}}],
        "users": [{"name": "fixture-only"}],
    }
    monkeypatch.setattr(subprocess, "check_output", lambda args: json.dumps(value).encode())
    assert json.loads(scoped_config())["current-context"] == "scd-idea-generator"
    value["clusters"][0]["cluster"]["server"] = "https://public.example.com"
    with pytest.raises(ValueError, match="nonlocal"):
        scoped_config()
    value["contexts"].append({"name": "other-project"})
    with pytest.raises(ValueError, match="Exactly"):
        scoped_config()


def test_failed_agent_process_lookup_preserves_the_pid_record(tmp_path, monkeypatch):
    import subprocess

    from scripts.jenkins_agent import existing_agent

    record = tmp_path / "agent.pid"
    record.write_text("123", encoding="ascii")

    def denied(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(subprocess, "check_output", denied)
    with pytest.raises(subprocess.CalledProcessError):
        existing_agent(tmp_path)
    assert record.read_text() == "123"


def test_private_controller_account_is_stable_and_stays_in_outputs(tmp_path):
    import json

    from scripts.prepare_jenkins import private_home

    allowed = tmp_path / "outputs"
    home = private_home(allowed / "controller", allowed)
    before = (home / "local-account.json").read_bytes()
    value = json.loads(before)
    assert value["username"] == "nofal-admin" and len(value["password"]) >= 32
    private_home(home, allowed)
    assert (home / "local-account.json").read_bytes() == before
    with pytest.raises(ValueError, match="inside project outputs"):
        private_home(tmp_path / "elsewhere", allowed)
