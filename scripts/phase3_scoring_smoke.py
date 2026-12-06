"""Actual native base-model diagnostic, explicitly separate from held-out evaluation."""

import argparse
import json
import time
from pathlib import Path
from typing import Any

from services.kb.embedding import LocalEmbedding
from services.kb.index import Index
from services.scorer.api import PROMPT_VERSION, LocalScorer
from services.validators.api import Validators
from shared.contracts import Evidence, Goal, IdeaInput, Profile
from shared.scoring import ScoreRequest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--embedding-dir", type=Path, required=True)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="llama3.2:3b")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    index = Index(args.database, LocalEmbedding(args.embedding_dir))
    found = index.search("open source workflow automation n8n Activepieces Zapier", limit=8)
    value = ScoreRequest(
        role="demand",
        idea=IdeaInput(
            title="Scoped workflow automation helper",
            text="Automate repetitive developer tasks and connect existing tools for a student team.",
            target_customer="Small software teams",
            estimated_hours=100,
        ),
        profile=Profile(
            user_id="native-smoke",
            skills=["python", "typescript"],
            hours_per_week=10,
            weeks_available=12,
            team_size=2,
            compute="laptop",
            goal=Goal.PORTFOLIO,
            interests=["developer tools"],
        ),
        evidence=[Evidence.model_validate(e) for e in found["evidence"]],
        features={
            "n_sources": len({e["independent_source"] for e in found["evidence"]}),
            "source_type": "Public product descriptions, not observed demand",
        },
    )

    class Adapter:
        def call(
            self,
            method: str,
            path: str,
            body: dict[str, Any] | None = None,
            params: dict[str, Any] | None = None,
        ) -> Any:
            return (
                LocalScorer(args.ollama_url, args.model)
                .score(ScoreRequest.model_validate(body))
                .model_dump(mode="json")
            )

    started = time.perf_counter()
    result = Validators(Adapter()).execute(value)
    report = {
        "scope": "Native base Ollama and public index; not fine-tuned, Kubernetes or held-out evaluation",
        "prompt_version": PROMPT_VERSION,
        "model": args.model,
        "embedding_snapshot": index.snapshot()["snapshot"],
        "roles": result["agents"],
        "scores": result["scores"],
        "tokens_in": result["tokens_in"],
        "tokens_out": result["tokens_out"],
        "cost_usd": result["cost_usd"],
        "elapsed_seconds": time.perf_counter() - started,
        "evidence_ids": [e.evidence_id for e in value.evidence],
        "limitation": "Exact attribution is checked; excerpt presence does not prove score correctness.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "scores": [(s["dimension"], s["score"]) for s in result["scores"]],
                "elapsed_seconds": report["elapsed_seconds"],
                "prompt_version": PROMPT_VERSION,
            }
        )
    )


if __name__ == "__main__":
    main()
