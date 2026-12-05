"""Bounded evidence checks; only M11 applies accepted score adjustments."""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from services.orchestrator.real import ValidateWorkflow
from services.tools.policy import sanitize
from shared.agents import AgentReply, AgentRequest, Claim
from shared.contracts import Verdict, VerdictInput
from shared.guardrails import check_support
from shared.revisions import AcceptedObjection, ChallengeOutcome, RevisionOrigin, ScoredEvaluation
from shared.runtime import Service


class ChallengeWorkflow:
    def __init__(self, validate: ValidateWorkflow, critic: Service):
        self.flow, self.critic = validate, critic

    def execute(self, run: dict[str, Any], response: dict[str, Any] | None = None) -> None:
        flow = self.flow
        pending = run.get("pending") or {}
        expected = run["status"]
        if expected.startswith("WAITING_"):
            if datetime.fromisoformat(pending["expires_at"]) < datetime.now(UTC):
                flow.update(run, "TIMED_OUT", expected, error="Challenge approval expired")
                return
            if not (response or {}).get("approved"):
                flow.update(run, "DECLINED", expected)
                flow.event(
                    run,
                    "approval",
                    "supervisor",
                    "Challenge declined; no critic model call made",
                    {"approved": False},
                )
                return
        try:
            flow.update(run, "RUNNING", expected, pending={"lease": uuid.uuid4().hex})
        except HTTPException as error:
            if error.status_code == 409:
                return
            raise
        try:
            origin = RevisionOrigin.model_validate(run["input"]["origin"])
            assert origin.challenge is not None
            objection = origin.challenge
            if sanitize(objection.objection)[0] != objection.objection:
                flow.event(
                    run,
                    "error",
                    "input-guard",
                    "Model-directed objection instructions rejected",
                    {"injection_blocked": True},
                )
                raise ValueError("Model-directed instructions cannot be submitted as an objection")
            snapshot = ScoredEvaluation.model_validate(
                flow.store.call(
                    "GET", f"/runs/{origin.base_run_id}/evaluation", params={"user_id": run["user_id"]}
                )
            )
            baseline = VerdictInput.model_validate(
                {
                    **snapshot.input.model_dump(mode="json"),
                    "idea_id": run["idea_id"],
                    "run_id": run["run_id"],
                    "version": run["version"],
                    "scores": [s.model_dump(mode="json") for s in snapshot.original_scores],
                }
            )
            identity = hashlib.sha256(
                json.dumps(
                    {
                        "idea": run["idea_id"],
                        "dimension": objection.dimension,
                        "objection": " ".join(objection.objection.casefold().split()),
                        "evidence_ids": sorted(objection.evidence_ids),
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            accepted = list(snapshot.accepted_objections)
            status: Any = "unverified"
            reason = "No supported numeric claim exists in this dimension; no score was reduced"
            score = next((s for s in baseline.scores if s.dimension == objection.dimension), None)
            already = any(o.id == identity for o in accepted)
            needs_model = not already and score is not None and score.score is not None and len(accepted) < 30
            if already:
                status, reason = "already_applied", "This objection was already applied; no repeated penalty"
            elif len(accepted) >= 30:
                reason = "This chain reached the bounded objection limit; create a fresh evaluation"
            reservation = 16384 if needs_model else 0
            if reservation > flow.hard_token_limit:
                raise ValueError("Challenge exceeds the hard model allowance")
            if reservation > flow.token_budget and expected != "WAITING_APPROVAL":
                flow.pause(
                    run,
                    "approval",
                    {},
                    reserved_tokens=reservation,
                    budget_tokens=flow.token_budget,
                    message="Critic checking exceeds the automatic allowance. Approve or decline.",
                )
                return
            if needs_model:
                if expected == "WAITING_APPROVAL":
                    flow.event(
                        run,
                        "approval",
                        "supervisor",
                        "Challenge allowance approved",
                        {"approved": True, "reserved_tokens": reservation},
                    )
                evidence = [e for e in baseline.evidence if e.evidence_id in objection.evidence_ids]
                value = AgentRequest(
                    operation="critique",
                    purpose="objection",
                    profile=baseline.profile,
                    topic=f"Objection to the {objection.dimension} scoring premise",
                    evidence=evidence,
                    claims=[
                        Claim(
                            claim_id=identity,
                            text=objection.objection,
                            original_claim=score.reason if score else None,
                            evidence_ids=objection.evidence_ids,
                        )
                    ],
                )
                flow.event(
                    run,
                    "agent",
                    "critic",
                    "Checking the objection against its saved evidence",
                    {"evidence_ids": objection.evidence_ids},
                )
                reply = AgentReply.model_validate(
                    flow.recorded_call(run, self.critic, "critic", "/check", value.model_dump(mode="json"))
                )
                if reply.tokens_in + reply.tokens_out > reservation:
                    raise ValueError("Critic exceeded reserved model use")
                flow.event(
                    run,
                    "spend",
                    "critic",
                    "Critic model usage recorded",
                    {
                        "tokens_in": reply.tokens_in,
                        "tokens_out": reply.tokens_out,
                        "cost_usd": None,
                        "cost_measured": False,
                        "model": reply.model,
                        "attempts": reply.attempts,
                        "error": reply.error,
                    },
                )
                reason = "The critic could not verify the objection; no score was reduced"
                if not reply.error and len(reply.judgements) == 1:
                    judgement = reply.judgements[0]
                    attributed = (
                        judgement.claim_id == identity
                        and set(judgement.evidence_ids) <= set(objection.evidence_ids)
                        and check_support(judgement.support, judgement.evidence_ids, evidence)
                    )
                    if attributed and judgement.confidence >= 0.7:
                        if judgement.status == "supported":
                            status = "accepted"
                            reason = judgement.reason
                            accepted.append(
                                AcceptedObjection(
                                    id=identity,
                                    dimension=objection.dimension,
                                    evidence_ids=judgement.evidence_ids,
                                    objection=objection.objection,
                                )
                            )
                        elif judgement.status == "contradicted":
                            status = "defended"
                            reason = judgement.reason
            adjusted = flow.verdict.call(
                "POST",
                "/challenge",
                {
                    "baseline": baseline.model_dump(mode="json"),
                    "objections": [o.model_dump(mode="json") for o in accepted],
                },
            )
            evaluated = VerdictInput.model_validate(adjusted["input"])
            verdict = Verdict.model_validate(adjusted["verdict"])
            outcome = ChallengeOutcome(
                status=status,
                dimension=objection.dimension,
                objection=objection.objection,
                reason=reason,
                evidence_ids=objection.evidence_ids,
            )
            recorded = ScoredEvaluation(
                idea=snapshot.idea,
                input=evaluated,
                original_scores=snapshot.original_scores,
                accepted_objections=accepted,
                challenge=outcome,
            )
            flow.update(
                run,
                "SUCCEEDED",
                result=verdict.model_dump(mode="json"),
                evaluation=recorded.model_dump(mode="json"),
            )
            flow.event(
                run,
                "result",
                "verdict-engine",
                "Challenge evaluated by deterministic rules",
                {
                    "challenge": outcome.model_dump(mode="json"),
                    "verdict": verdict.verdict,
                    "version": run["version"],
                },
            )
        except Exception as error:
            flow.update(
                run,
                "FAILED",
                error=f"Challenge failed closed ({type(error).__name__}); no score adjustment fabricated",
            )
            flow.event(
                run, "error", "supervisor", "Challenge could not complete", {"type": type(error).__name__}
            )
