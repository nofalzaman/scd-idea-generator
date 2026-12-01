"""Persisted Validate checkpoints; external facts are never replaced with fixtures."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException

from services.scorer.api import messages
from services.tools.policy import sanitize
from shared.contracts import DimensionScore, Evidence, IdeaInput, Profile, Verdict, VerdictInput
from shared.runtime import Service
from shared.scoring import ROLES, ScoreRequest, abstain, validate_scores


class ValidateWorkflow:
    def __init__(
        self,
        store: Service,
        verdict: Service,
        kb: Service,
        validators: Service,
        token_budget: int = 80000,
        hard_token_limit: int = 200000,
    ):
        self.store, self.verdict, self.kb, self.validators = store, verdict, kb, validators
        self.token_budget, self.hard_token_limit = token_budget, hard_token_limit

    def event(
        self, run: dict[str, Any], kind: str, agent: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        self.store.call(
            "POST",
            f"/runs/{run['run_id']}/events",
            {
                "kind": kind,
                "agent": agent,
                "message": message,
                "data": data or {},
            },
            {"user_id": run["user_id"]},
        )

    def update(self, run: dict[str, Any], status: str, expected: str = "RUNNING", **fields: Any) -> Any:
        return self.store.call(
            "PUT",
            f"/runs/{run['run_id']}",
            {
                "status": status,
                "expected_status": expected,
                **fields,
            },
            {"user_id": run["user_id"]},
        )

    def pause(self, run: dict[str, Any], kind: str, context: dict[str, Any], **prompt: Any) -> None:
        pending = {
            "kind": kind,
            "context": context,
            "expires_at": (datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
            **prompt,
        }
        self.update(run, "WAITING_" + kind.upper(), pending=pending)
        self.event(
            run, kind, "supervisor", prompt["message"], {k: v for k, v in pending.items() if k != "context"}
        )

    def execute(self, run: dict[str, Any], response: dict[str, Any] | None = None) -> None:
        expected = run["status"]
        pending = run.get("pending") or {}
        if expected.startswith("WAITING_"):
            if datetime.fromisoformat(pending["expires_at"]) < datetime.now(UTC):
                self.update(run, "TIMED_OUT", expected, error="Decision expired; start a new run")
                return
            if expected == "WAITING_APPROVAL" and not (response or {}).get("approved"):
                self.update(run, "DECLINED", expected)
                self.event(run, "state", "supervisor", "Approval declined; no model call was made")
                return
        try:
            # Unique lease data makes a racing duplicate claim conflict rather than replay work.
            self.update(run, "RUNNING", expected, pending={"lease": uuid.uuid4().hex})
        except HTTPException as error:
            if error.status_code == 409:
                return
            raise
        started = time.monotonic()
        try:
            context = pending.get("context", {})
            idea = IdeaInput.model_validate(context.get("idea", run["input"]["idea"]))
            if expected == "WAITING_CLARIFICATION":
                changes = {
                    k: v
                    for k, v in (response or {}).items()
                    if k in ("target_customer", "estimated_hours") and v is not None
                }
                idea = IdeaInput.model_validate({**idea.model_dump(), **changes})
                # A changed target changes retrieval; effort-only answers retain the source snapshot.
                if "target_customer" in changes:
                    context.pop("evidence", None)
                self.event(
                    run,
                    "clarification",
                    "supervisor",
                    "Student clarification accepted",
                    {"accepted": True, "answers": changes, "effective_idea": idea.model_dump(mode="json")},
                )
            if expected == "WAITING_APPROVAL":
                self.event(
                    run,
                    "approval",
                    "supervisor",
                    "Student approved the reserved model budget",
                    {
                        "approved": True,
                        "reserved_tokens": pending.get("reserved_tokens"),
                        "budget_tokens": pending.get("budget_tokens"),
                    },
                )
            if sanitize(idea.text)[0] != idea.text:
                raise ValueError("Remove model-directed instructions from the idea before validating")
            profile = Profile.model_validate(run["input"]["profile"])
            if "evidence" not in context:
                self.event(run, "tool", "retriever", "Retrieving real source evidence")
                found = self.kb.call(
                    "POST",
                    "/search",
                    {
                        "question": f"{idea.title} {idea.text} {idea.target_customer or ''}",
                        "limit": 8,
                    },
                )
                context["evidence"] = found["evidence"]
                self.event(
                    run,
                    "tool",
                    "retriever",
                    "Retrieved source snapshot",
                    {
                        "snapshot": found.get("snapshot"),
                        "evidence_ids": [e["evidence_id"] for e in found["evidence"]],
                    },
                )
            evidence = [Evidence.model_validate(e) for e in context["evidence"]]
            if any(e.synthetic for e in evidence):
                raise ValueError("A real run cannot consume synthetic evidence")
            features: dict[str, Any] = {
                "n_sources": len({e.independent_source for e in evidence}),
                "n_platforms": len({e.source for e in evidence}),
                "available_person_hours": profile.available_hours,
                "student_estimated_hours": idea.estimated_hours,
                "source_type": "Public descriptions; not proof of customer demand",
            }
            request = ScoreRequest(
                role="demand", idea=idea, profile=profile, evidence=evidence, features=features
            )
            context["idea"] = idea.model_dump(mode="json")
            sufficient = features["n_sources"] >= 3 and features["n_platforms"] >= 2
            too_large = idea.estimated_hours is not None and idea.estimated_hours > profile.available_hours
            needs_model = sufficient and not too_large
            if needs_model and (idea.target_customer is None or idea.estimated_hours is None):
                fields = [
                    name for name in ("target_customer", "estimated_hours") if getattr(idea, name) is None
                ]
                self.pause(
                    run,
                    "clarification",
                    context,
                    fields=fields,
                    message="Who is the target customer and what is your estimated effort in person-hours? "
                    "These answers affect retrieval and the feasibility gate.",
                )
                return
            reservation = (
                sum(
                    2
                    * (
                        sum(
                            len(m["content"].encode("utf-8"))
                            for m in messages(request.model_copy(update={"role": role}))
                        )
                        + 700
                    )
                    for role in ROLES
                )
                if needs_model
                else 0
            )
            if reservation > self.hard_token_limit:
                raise ValueError("Idea/evidence exceeds the server's hard model budget; shorten the scope")
            if needs_model and reservation > self.token_budget and expected != "WAITING_APPROVAL":
                self.pause(
                    run,
                    "approval",
                    context,
                    reserved_tokens=reservation,
                    budget_tokens=self.token_budget,
                    message="Scoring exceeds the automatic run allowance. Approve or decline.",
                )
                return
            if needs_model:
                self.event(
                    run,
                    "agent",
                    "validators",
                    "Starting four parallel scorers for six dimensions",
                    {
                        "roles": {r: [d.value for d in ds] for r, ds in ROLES.items()},
                        "reserved_tokens_upper_bound": reservation,
                    },
                )
                result = self.validators.call("POST", "/validate", request.model_dump(mode="json"))
                scores = [DimensionScore.model_validate(s) for s in result["scores"]]
                for role, dimensions in ROLES.items():
                    validate_scores(
                        request.model_copy(update={"role": role}),
                        [s for s in scores if s.dimension in dimensions],
                    )
                    self.event(run, "agent", role, "Scoring agent finished", result["agents"][role])
                if result["tokens_in"] + result["tokens_out"] > reservation:
                    raise ValueError("Reported model use exceeds the reserved hard bound")
                self.event(
                    run,
                    "spend",
                    "supervisor",
                    "Local model usage recorded",
                    {
                        "tokens_in": result["tokens_in"],
                        "tokens_out": result["tokens_out"],
                        "cost_usd": result["cost_usd"],
                        "hosted_provider_configured": False,
                    },
                )
            else:
                scores = [
                    s
                    for role in ROLES
                    for s in abstain(
                        request.model_copy(update={"role": role}),
                        "Known effort exceeds profile; model not needed"
                        if too_large
                        else "Evidence gate lacks source/platform diversity; no model call made",
                    )
                ]
            value = VerdictInput.model_validate(
                {
                    "idea_id": run["idea_id"],
                    "version": run["version"],
                    "run_id": run["run_id"],
                    "profile": profile.model_dump(mode="json"),
                    "evidence": [e.model_dump(mode="json") for e in evidence],
                    "scores": [s.model_dump(mode="json") for s in scores],
                    "facts": {"estimated_hours": idea.estimated_hours},
                }
            )
            verdict = Verdict.model_validate(
                self.verdict.call("POST", "/verdict", value.model_dump(mode="json"))
            )
            self.update(run, "SUCCEEDED", result=verdict.model_dump(mode="json"))
            self.event(
                run,
                "result",
                "verdict-engine",
                "Deterministic verdict ready",
                {
                    "verdict": verdict.verdict,
                    "missing": verdict.missing,
                    "synthetic": False,
                    "elapsed_seconds": time.monotonic() - started,
                    "scoring_stage": "base-model; fine-tuning and human calibration pending",
                },
            )
        except Exception as error:
            # Never persist exception text, which might contain credentials or untrusted payloads.
            self.update(
                run,
                "FAILED",
                error=f"Real validation failed closed ({type(error).__name__}); no fixture substituted",
            )
            self.event(
                run,
                "error",
                "supervisor",
                "Run failed; inspect the dependency status and retry",
                {"type": type(error).__name__},
            )
