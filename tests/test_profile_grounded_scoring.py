"""Synthetic development fixtures, separate from reviewed held-out labels."""

import json

import httpx

from services.scorer.api import PROMPT_VERSION, LocalScorer, messages
from tests.test_real_validation import request


def feasibility():
    value = request().model_copy(update={"role": "feasibility"})
    return value


def test_profile_inference_is_role_scoped_and_uses_derived_person_hours():
    value = feasibility()
    prompt = messages(value)
    assert PROMPT_VERSION == "scoring@v4"
    assert "A source need not evaluate this exact proposed project" in prompt[0]["content"]
    assert "confidence must be at most 0.7" in prompt[0]["content"]
    assert "A source need not evaluate" not in messages(request())[0]["content"]
    user = json.loads(prompt[1]["content"])
    assert user["computed_features"]["available_person_hours"] == (
        value.profile.hours_per_week * value.profile.weeks_available * value.profile.team_size
    )


def test_cautious_score_still_requires_exact_cited_support():
    value = feasibility()

    def scorer(valid):
        evidence = value.evidence[0]
        output = {
            "scores": [
                {
                    "dimension": dimension,
                    "score": 3,
                    "confidence": 0.6,
                    "evidence_ids": [evidence.evidence_id],
                    "reason": "A cautious fixture inference from tool support and the profile.",
                    "support": [
                        {
                            "evidence_id": evidence.evidence_id,
                            "quote": evidence.quote if valid else "Fabricated source excerpt",
                        }
                    ],
                }
                for dimension in ["feasibility", "learning"]
            ]
        }
        return LocalScorer(
            "http://fixture",
            "fixture-base",
            httpx.MockTransport(
                lambda r: httpx.Response(200, json={"message": {"content": json.dumps(output)}})
            ),
        )

    assert scorer(True).score(value).error is None
    rejected = scorer(False).score(value)
    assert rejected.error and all(score.score is None for score in rejected.scores)
