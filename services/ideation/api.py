"""M8 bounded proposal, gap-check and skeptic pass. M11 alone decides verdicts."""

from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field

from services.scorer.agents import messages
from shared.agents import AgentReply, AgentRequest, Claim, Hypothesis
from shared.contracts import Contract, Evidence, Profile
from shared.discovery import DroppedIdea
from shared.guardrails import check_support
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth


class DebateRequest(Contract):
    topic: str = Field(min_length=2, max_length=700)
    profile: Profile
    evidence: list[Evidence] = Field(max_length=8)
    token_allowance: int = Field(ge=0, le=200000)


class DebateReply(Contract):
    hypotheses: list[Hypothesis] = Field(default_factory=list, max_length=3)
    dropped: list[DroppedIdea] = Field(default_factory=list, max_length=3)
    missing: list[str] = Field(default_factory=list)
    debate_rounds: int = Field(default=0, ge=0, le=3)
    agents: list[dict[str, Any]] = Field(default_factory=list, max_length=3)
    reserved_tokens: int = Field(default=0, ge=0)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)


# Every call rejects context+output above 8192 and retries at most once. Three calls total.
RESERVATION = 8192 * 2 * 3


class Ideation:
    def __init__(self, scorer: Service, critic: Service):
        self.scorer, self.critic = scorer, critic

    def execute(self, value: DebateRequest) -> DebateReply:
        request = AgentRequest(
            operation="ideate", profile=value.profile, topic=value.topic, evidence=value.evidence
        )
        if not value.evidence:
            return DebateReply(missing=["No real source evidence available"])
        if value.token_allowance < RESERVATION:
            raise HTTPException(409, "Supervisor approval/reservation required before ideation")
        result = DebateReply(reserved_tokens=RESERVATION)
        # No provider call is allowed when the initial context already exceeds the adapter bound.
        if sum(len(m["content"].encode("utf-8")) for m in messages(request)) + 1200 > 8192:
            return DebateReply(missing=["Evidence context exceeds the local model bound; narrow the niche"])
        try:
            reply = AgentReply.model_validate(
                self.scorer.call("POST", "/agent", request.model_dump(mode="json"))
            )
            self.record(result, "ideator", reply)
            if reply.error or reply.judgements:
                result.missing.append("Ideator unavailable or produced no valid hypotheses")
                return result
            for proposal in reply.hypotheses:
                if not check_support(proposal.support, proposal.evidence_ids, value.evidence):
                    raise ValueError("Unknown proposal attribution")
                if proposal.idea.estimated_hours is not None:
                    raise ValueError("Generated effort is not a student estimate")
            survivors = reply.hypotheses
            if not survivors:
                result.missing.append("No evidence-backed hypotheses proposed")
                return result
            result.debate_rounds = 1
            # One bounded round: gap analyst then skeptic. Stop early on missing evidence.
            for role in ("gap-analyst", "skeptic"):
                claims = [
                    Claim(claim_id=f"candidate-{i}", text=p.rationale, evidence_ids=p.evidence_ids)
                    for i, p in enumerate(survivors)
                ]
                critique = AgentRequest(
                    operation="critique",
                    profile=value.profile,
                    topic=f"{role}: check factual premises and unsupported gap assertions. {value.topic}",
                    evidence=value.evidence,
                    claims=claims,
                )
                judged = AgentReply.model_validate(
                    self.critic.call("POST", "/check", critique.model_dump(mode="json"))
                )
                self.record(result, role, judged)
                if judged.error or len(judged.judgements) != len(claims):
                    result.missing.append(f"{role} could not verify candidate premises")
                    survivors = []
                    break
                by_id = {j.claim_id: j for j in judged.judgements}
                if set(by_id) != {c.claim_id for c in claims}:
                    raise ValueError("Missing or repeated critique claims")
                accepted = []
                for i, proposal in enumerate(survivors):
                    judgement = by_id[f"candidate-{i}"]
                    if judgement.status != "insufficient" and not check_support(
                        judgement.support, judgement.evidence_ids, value.evidence
                    ):
                        raise ValueError("Unattributed critique")
                    if not set(judgement.evidence_ids) <= set(proposal.evidence_ids):
                        raise ValueError("Unrequested critique attribution")
                    if judgement.status == "contradicted" and judgement.confidence >= 0.7:
                        result.dropped.append(
                            DroppedIdea(
                                title=proposal.idea.title,
                                reason=judgement.reason,
                                evidence_ids=judgement.evidence_ids,
                            )
                        )
                    elif judgement.status == "supported" and judgement.confidence >= 0.7:
                        accepted.append(proposal)
                    else:
                        result.missing.append(
                            f"Premise unverified for {proposal.idea.title}; collect more evidence"
                        )
                survivors = accepted
                if not survivors:
                    break
            result.hypotheses = survivors
            if not survivors and not result.missing:
                result.missing.append("All proposed ideas were defeated by attributed evidence")
            return result
        except (HTTPException, ValueError, KeyError, TypeError):
            result.hypotheses = []
            result.missing.append("Debate failed closed; no unverified hypothesis was promoted")
            return result

    @staticmethod
    def record(result: DebateReply, role: str, reply: AgentReply) -> None:
        result.tokens_in += reply.tokens_in
        result.tokens_out += reply.tokens_out
        if result.tokens_in + result.tokens_out > result.reserved_tokens:
            raise ValueError("Model usage exceeds the reserved hard bound")
        result.agents.append(
            {
                "agent": role,
                "model": reply.model,
                "prompt_version": reply.prompt_version,
                "attempts": reply.attempts,
                "error": reply.error,
            }
        )


def create_app(
    settings: Settings | None = None, scorer: Service | None = None, critic: Service | None = None
) -> FastAPI:
    settings = settings or Settings.from_env("ideation")
    scorer = scorer or ServiceClient(settings.urls["scorer"], settings.service_token, timeout=190)
    critic = critic or ServiceClient(settings.urls["critic"], settings.service_token, timeout=195)
    worker = Ideation(scorer, critic)
    app = FastAPI(title="M8 bounded ideation")

    def ready() -> bool:
        try:
            return all(s.call("GET", "/ready")["status"] == "ready" for s in (scorer, critic))
        except HTTPException:
            return False

    health_routes(app, "M8", ready)

    @app.post("/discover", response_model=DebateReply, dependencies=[Depends(internal_auth(settings))])
    def discover(value: DebateRequest) -> DebateReply:
        return worker.execute(value)

    return app
