"""Export the source-of-truth contracts, or fail CI if checked-in schemas drift."""

import argparse
import json
from pathlib import Path

from shared.application import (
    ApprovalInput,
    ClarificationInput,
    Credentials,
    EventInput,
    RunCreate,
    RunSnapshot,
    RunUpdate,
    StartRunReply,
)
from shared.contracts import (
    DimensionScore,
    Evidence,
    IdeaCard,
    IdeaInput,
    Profile,
    ProfileInput,
    RunEvent,
    TraceRecord,
    Verdict,
    VerdictInput,
)
from shared.discovery import DiscoveryResult
from shared.revisions import ChallengeInput, ScoredEvaluation, WhatIfInput

MODELS = (
    ScoredEvaluation,
    ChallengeInput,
    WhatIfInput,
    DiscoveryResult,
    ApprovalInput,
    ClarificationInput,
    Credentials,
    EventInput,
    RunCreate,
    RunUpdate,
    RunSnapshot,
    StartRunReply,
    ProfileInput,
    Profile,
    IdeaCard,
    Evidence,
    DimensionScore,
    IdeaInput,
    VerdictInput,
    Verdict,
    RunEvent,
    TraceRecord,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = Path(__file__).resolve().parents[1] / "schemas"
    target.mkdir(exist_ok=True)
    for model in MODELS:
        path = target / f"{model.__name__}.json"
        text = json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"Schema drift: run python -m shared.export_schemas ({path.name})")
        else:
            path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
