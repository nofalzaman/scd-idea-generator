import pytest
from fastapi import HTTPException

from scripts.inference_probe import ObservedScorer, isolated_target


def deployment(fallback="false"):
    return {
        "metadata": {"name": "scorer-experiment"},
        "spec": {
            "template": {
                "spec": {
                    "containers": [
                        {
                            "image": "scd/scorer:fixture",
                            "env": [
                                {"name": "GEMINI_FALLBACK_ENABLED", "value": fallback},
                                {"name": "SCORING_MODEL", "value": "scd-qwen-tuned:experiment-v1"},
                            ],
                        }
                    ]
                }
            }
        },
    }


def test_diagnostic_refuses_hosted_or_student_facing_target():
    assert isolated_target(deployment())["model"] == "scd-qwen-tuned:experiment-v1"
    for value in ["true", None]:
        with pytest.raises(ValueError, match="disabled"):
            isolated_target(deployment(value))
    value = deployment()
    value["metadata"]["name"] = "scorer"
    with pytest.raises(ValueError, match="isolated"):
        isolated_target(value)


def test_capacity_failure_is_recorded_without_private_error_or_request_body():
    class Failed:
        def call(self, *args, **kwargs):
            raise HTTPException(429, "private detail must not be published")

    observed = ObservedScorer(Failed())
    with pytest.raises(HTTPException):
        observed.call("POST", "/score", {"role": "demand", "private_profile": "not public"})
    assert observed.rows[0]["status"] == 429 and observed.rows[0]["error"] is True
    assert "private" not in str(observed.rows)
