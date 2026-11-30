from datetime import UTC, datetime

import pytest

from shared.contracts import Dimension, VerdictInput


@pytest.fixture
def example() -> VerdictInput:
    """The brief's example with explicitly synthetic evidence; not evaluation data."""
    dimensions = list(Dimension)
    scores = [3.5, 2.0, 3.0, 4.0, 3.5, 4.5]
    return VerdictInput.model_validate(
        {
            "idea_id": "fixture-example",
            "run_id": "fixture-run",
            "version": 1,
            "profile": {
                "user_id": "fixture-user",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "evidence": [
                {
                    "evidence_id": f"fixture-{n}#c0",
                    "card_id": f"fixture-{n}",
                    "quote": "Synthetic evidence for the deterministic worked example.",
                    "source": "hackernews" if n % 2 else "github",
                    "url": f"https://example.org/fixture/{n}",
                    "retrieved_at": datetime.now(UTC),
                    "independent_source": f"fixture-organization-{n}",
                    "synthetic": True,
                }
                for n in range(5)
            ],
            "scores": [
                {
                    "dimension": d,
                    "score": s,
                    "confidence": 0.6 if d == Dimension.COMPETITION else 0.8,
                    "evidence_ids": ["fixture-0#c0"],
                    "reason": "Synthetic worked-example score",
                    "rubric_version": f"{d}@v1",
                    "model": "fixture",
                }
                for d, s in zip(dimensions, scores, strict=True)
            ],
            "facts": {"estimated_hours": 100},
        }
    )
