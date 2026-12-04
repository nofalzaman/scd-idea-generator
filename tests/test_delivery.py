"""Delivery guard fixtures; never publish an image or mutate a cluster."""

import pytest

from scripts import delivery

SHA = "a" * 40


def test_release_guard_rejects_dev_or_stale_main(monkeypatch):
    monkeypatch.setattr(delivery, "source_sha", lambda: SHA)
    monkeypatch.setattr(delivery, "output", lambda args: "b" * 40 + "\trefs/heads/main")
    with pytest.raises(ValueError, match="exact current origin/main"):
        delivery.require_main(SHA)
    monkeypatch.setattr(delivery, "output", lambda args: SHA + "\trefs/heads/main")
    delivery.require_main(SHA)


def test_registry_render_preserves_public_images_and_replaces_every_module(monkeypatch):
    plan = {
        "namespace": "nofalz",
        "sha": SHA,
        "modules": [{"name": "tools", "image": delivery.image_name("nofalz", "tools", SHA)}],
    }
    monkeypatch.setattr(delivery, "validate_plan", lambda value: None)
    monkeypatch.setattr(
        delivery, "output", lambda args: "image: scd/tools:COMMIT_SHA\nimage: postgres@sha256:fixture"
    )
    value = delivery.rendered(plan)
    assert "nofalz/scd-idea-generator-tools:" + SHA in value
    assert "postgres@sha256:fixture" in value
    monkeypatch.setattr(delivery, "output", lambda args: "image: scd/unknown:COMMIT_SHA")
    with pytest.raises(ValueError, match="placeholder"):
        delivery.rendered(plan)


def test_rollout_smoke_rejects_old_image_and_unobserved_generation():
    image = delivery.image_name("nofalz", "tools", SHA)
    plan = {"modules": [{"name": "tools", "image": image, "dockerfile": "services/tools/Dockerfile"}]}
    item = {
        "metadata": {"name": "tools", "generation": 3},
        "spec": {"replicas": 1, "template": {"spec": {"containers": [{"name": "tools", "image": image}]}}},
        "status": {
            "observedGeneration": 3,
            "replicas": 1,
            "updatedReplicas": 1,
            "readyReplicas": 1,
            "availableReplicas": 1,
        },
    }
    assert delivery.verify_deployments(plan, [item])[0]["ready_replicas"] == 1
    item["status"]["observedGeneration"] = 2
    with pytest.raises(ValueError, match="not fully available"):
        delivery.verify_deployments(plan, [item])
    item["status"]["observedGeneration"] = 3
    item["spec"]["template"]["spec"]["containers"][0]["image"] = "old:image"
    with pytest.raises(ValueError, match="image differs"):
        delivery.verify_deployments(plan, [item])
    with pytest.raises(ValueError, match="absent"):
        delivery.verify_deployments(plan, [])


def test_registry_namespace_cannot_inject_shell_or_registry_url():
    with pytest.raises(ValueError):
        delivery.image_name("nofalz; command", "tools", SHA)
    with pytest.raises(ValueError):
        delivery.image_name("https://example.org", "tools", SHA)


def test_initial_jenkins_job_has_safe_parameters_and_fixed_repository():
    import xml.etree.ElementTree as ET

    from scripts.jenkins_local import job_xml

    root = ET.fromstring(job_xml("nofal/ci/jenkins-delivery", "Jenkinsfile"))
    parameters = root.find("properties/hudson.model.ParametersDefinitionProperty/parameterDefinitions")
    defaults = {p.findtext("name"): p.findtext("defaultValue") for p in parameters}
    assert defaults == {"REGISTRY_NAMESPACE": "nofalz", "PUBLISH_IMAGES": "false", "DEPLOY_MAIN": "false"}
    assert (
        root.findtext("definition/scm/userRemoteConfigs/hudson.plugins.git.UserRemoteConfig/url")
        == "https://github.com/nofalzaman/scd-idea-generator.git"
    )


def test_checkout_normalization_changes_only_line_endings(tmp_path):
    from scripts.normalize_checkout import normalize

    path = tmp_path / "fixture.css"
    path.write_bytes(b"body {\r\n  color: red;\r\n}\r\n")
    expected = b"body {\n  color: red;\n}\n"
    assert normalize(path, expected)
    assert path.read_bytes() == expected
    assert not normalize(path, expected)
    path.write_bytes(b"body { color: blue; }\r\n")
    with pytest.raises(ValueError, match="semantic source change"):
        normalize(path, expected)


def test_cuda_training_image_is_scanned_as_the_exact_local_artifact(monkeypatch):
    from scripts import delivery

    checked = []
    verified = []
    monkeypatch.setattr(delivery, "verify_image", lambda image, sha: verified.append((image, sha)))
    monkeypatch.setattr(delivery, "checked", lambda args: checked.append(args))
    delivery.scan_training_image("fixture/finetune:" + "a" * 40, "a" * 40)
    assert verified == [("fixture/finetune:" + "a" * 40, "a" * 40)]
    assert checked[0][-1] == "fixture/finetune:" + "a" * 40
    assert "CRITICAL" in checked[0] and "--exit-code" in checked[0]
    assert any("@sha256:" in arg for arg in checked[0])
