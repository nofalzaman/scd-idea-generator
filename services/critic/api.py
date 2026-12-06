"""M12 attributed claim checking. Model judgements are not human truth labels."""

from fastapi import Depends, FastAPI, HTTPException

from shared.agents import AgentReply, AgentRequest
from shared.guardrails import check_support
from shared.runtime import Service, ServiceClient, Settings, health_routes, internal_auth


class Critic:
    def __init__(self, scorer: Service):
        self.scorer = scorer

    def execute(self, value: AgentRequest) -> AgentReply:
        if value.operation != "critique":
            raise HTTPException(422, "Critic accepts only claim checking")
        try:
            reply = AgentReply.model_validate(
                self.scorer.call("POST", "/agent", value.model_dump(mode="json"))
            )
            if reply.error:
                return reply
            claims = {c.claim_id: c for c in value.claims}
            if reply.hypotheses or len(reply.judgements) != len(claims):
                raise ValueError("Unexpected critic output")
            if {j.claim_id for j in reply.judgements} != set(claims):
                raise ValueError("Missing claims")
            for judgement in reply.judgements:
                if not set(judgement.evidence_ids) <= set(claims[judgement.claim_id].evidence_ids):
                    raise ValueError("Unknown claim reference")
                if judgement.status == "insufficient":
                    if judgement.confidence or judgement.support or judgement.evidence_ids:
                        raise ValueError("Invalid abstention")
                elif not check_support(judgement.support, judgement.evidence_ids, value.evidence):
                    raise ValueError("Unattributed judgement")
            return reply
        except (HTTPException, ValueError, KeyError, TypeError):
            return AgentReply(
                model="unavailable", attempts=0, error="Critic unavailable or invalid; claim unverified"
            )


def create_app(settings: Settings | None = None, scorer: Service | None = None) -> FastAPI:
    settings = settings or Settings.from_env("critic")
    scorer = scorer or ServiceClient(settings.urls["scorer"], settings.service_token, timeout=190)
    critic = Critic(scorer)
    app = FastAPI(title="M12 claim critic")

    def ready() -> bool:
        try:
            return bool(scorer.call("GET", "/ready")["status"] == "ready")
        except HTTPException:
            return False

    health_routes(app, "M12", ready)

    @app.post("/check", response_model=AgentReply, dependencies=[Depends(internal_auth(settings))])
    def check(value: AgentRequest) -> AgentReply:
        return critic.execute(value)

    return app
