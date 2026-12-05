"""Persisted Discover parent checkpoints and separately validated child ideas."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from services.ideation.api import RESERVATION, DebateReply, DebateRequest
from services.orchestrator.real import ValidateWorkflow
from shared.application import TERMINAL
from shared.contracts import Evidence, Profile
from shared.discovery import DiscoveryCandidate, DiscoveryResult
from shared.guardrails import check_support
from shared.runtime import Service


class DiscoverWorkflow:
    def __init__(self, validate: ValidateWorkflow, ideation: Service):
        self.validate, self.ideation = validate, ideation
        self.store = validate.store

    def execute(self, run: dict[str, Any], response: dict[str, Any] | None = None) -> None:
        flow = self.validate
        pending = run.get("pending") or {}
        context = pending.get("context", {})
        expected = run["status"]
        if expected.startswith("WAITING_"):
            if datetime.fromisoformat(pending["expires_at"]) < datetime.now(UTC):
                flow.update(run, "TIMED_OUT", expected, error="Decision expired; start a new Discover run")
                return
            if expected == "WAITING_APPROVAL" and not context.get("child_run_id"):
                if not (response or {}).get("approved"):
                    flow.update(run, "DECLINED", expected)
                    flow.event(
                        run,
                        "approval",
                        "supervisor",
                        "Discover allowance declined; no model call made",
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
            if not context.get("prepared"):
                if "evidence" not in context:
                    idea = run["input"]["idea"]
                    found = flow.kb.call(
                        "POST",
                        "/search",
                        {
                            "question": f"{idea['title']} {idea['text']}",
                            "limit": 3,
                        },
                    )
                    context["evidence"] = found["evidence"]
                    flow.event(
                        run,
                        "tool",
                        "retriever",
                        "Discover source snapshot retrieved",
                        {
                            "snapshot": found.get("snapshot"),
                            "evidence_ids": [e["evidence_id"] for e in found["evidence"]],
                        },
                    )
                approved = expected == "WAITING_APPROVAL" and bool((response or {}).get("approved"))
                if RESERVATION > flow.hard_token_limit:
                    raise ValueError("Discover reservation exceeds the hard server limit")
                if context["evidence"] and RESERVATION > flow.token_budget and not approved:
                    flow.pause(
                        run,
                        "approval",
                        context,
                        reserved_tokens=RESERVATION,
                        budget_tokens=flow.token_budget,
                        message="Discover requires model allowance. Approve or decline before any call.",
                    )
                    return
                if approved:
                    flow.event(
                        run,
                        "approval",
                        "supervisor",
                        "Discover allowance approved",
                        {
                            "approved": True,
                            "reserved_tokens": RESERVATION,
                        },
                    )
                value = DebateRequest(
                    profile=Profile.model_validate(run["input"]["profile"]),
                    topic=run["input"]["idea"]["title"],
                    evidence=[Evidence.model_validate(e) for e in context["evidence"]],
                    token_allowance=RESERVATION,
                )
                result = DebateReply.model_validate(
                    flow.recorded_call(
                        run, self.ideation, "ideation", "/discover", value.model_dump(mode="json")
                    )
                )
                if result.tokens_in + result.tokens_out > RESERVATION:
                    raise ValueError("Discover model use exceeds reservation")
                for hypothesis in result.hypotheses:
                    if not check_support(hypothesis.support, hypothesis.evidence_ids, value.evidence):
                        raise ValueError("Unknown hypothesis attribution")
                    if hypothesis.idea.estimated_hours is not None:
                        raise ValueError("Effort must be supplied by the student")
                context.update(
                    prepared=True,
                    hypotheses=[p.model_dump(mode="json") for p in result.hypotheses],
                    dropped=[d.model_dump(mode="json") for d in result.dropped],
                    missing=result.missing,
                    debate_rounds=result.debate_rounds,
                    children=[],
                    index=0,
                    spent_reservation=RESERVATION if context["evidence"] else 0,
                )
                for agent in result.agents:
                    flow.event(run, "agent", agent["agent"], "Discover agent finished", agent)
                flow.event(
                    run,
                    "spend",
                    "supervisor",
                    "Discover model usage recorded",
                    {
                        "tokens_in": result.tokens_in,
                        "tokens_out": result.tokens_out,
                        "reserved_tokens": context["spent_reservation"],
                        "cost_usd": None,
                        "cost_measured": False,
                        "hosted_provider_configured": False,
                    },
                )
            hypotheses = context["hypotheses"]
            while context["index"] < len(hypotheses):
                index = context["index"]
                hypothesis = hypotheses[index]
                child = self.store.call(
                    "POST",
                    "/runs",
                    {
                        "user_id": run["user_id"],
                        "profile": run["input"]["profile"],
                        "idea": hypothesis["idea"],
                        "kind": "validate",
                        "request_id": f"{run['run_id']}-candidate-{index}",
                    },
                )
                remaining = max(0, flow.hard_token_limit - context["spent_reservation"])
                child_flow = ValidateWorkflow(
                    self.store,
                    flow.verdict,
                    flow.kb,
                    flow.validators,
                    token_budget=max(0, flow.token_budget - context["spent_reservation"]),
                    hard_token_limit=remaining,
                    cache=flow.cache,
                    trace_sink=flow.trace_sink,
                    hosted_fallback=flow.hosted_fallback,
                )
                if child["status"] == "QUEUED":
                    flow.event(
                        run,
                        "state",
                        "supervisor",
                        "Validating a Discover hypothesis",
                        {
                            "validation_run_id": child["run_id"],
                            "candidate_index": index,
                        },
                    )
                    child_flow.execute(child)
                elif context.get("child_run_id") == child["run_id"] and child["status"].startswith(
                    "WAITING_"
                ):
                    child_flow.execute(child, response)
                child = self.store.call("GET", f"/runs/{child['run_id']}", params={"user_id": run["user_id"]})
                if child["status"].startswith("WAITING_"):
                    context["child_run_id"] = child["run_id"]
                    child_pending = child["pending"]
                    flow.pause(
                        run,
                        child_pending["kind"],
                        context,
                        **{
                            k: v
                            for k, v in child_pending.items()
                            if k not in ("context", "expires_at", "kind")
                        },
                    )
                    return
                if child["status"] not in TERMINAL:
                    raise ValueError("Child Validate did not reach a resumable or terminal state")
                events = self.store.call(
                    "GET", f"/runs/{child['run_id']}/events", params={"user_id": run["user_id"]}
                )
                for event in events:
                    if event["kind"] in ("agent", "spend"):
                        flow.event(
                            run,
                            event["kind"],
                            event["agent"],
                            event["message"],
                            {**event["data"], "validation_run_id": child["run_id"]},
                        )
                reservations = [
                    e["data"].get("reserved_tokens_upper_bound", 0)
                    for e in events
                    if e["kind"] == "agent" and e["agent"] == "validators"
                ]
                context["spent_reservation"] += sum(reservations)
                if context["spent_reservation"] > flow.hard_token_limit:
                    raise ValueError("Aggregate Discover reservations exceed hard budget")
                context["children"].append(child)
                if not child.get("result"):
                    context["missing"].append(f"Validation {child['run_id']} ended {child['status']}")
                context["index"] += 1
                context.pop("child_run_id", None)
                response = None
            pairs = list(zip(hypotheses, context["children"], strict=True))

            def rank(pair: tuple[dict[str, Any], dict[str, Any]]) -> float:
                score = (pair[1].get("result") or {}).get("score")
                return -1.0 if score is None else float(score)

            pairs.sort(key=rank, reverse=True)
            candidates = [
                DiscoveryCandidate(
                    idea=p["idea"],
                    gap_evidence_ids=p["evidence_ids"],
                    rationale=p["rationale"],
                    validation_run_id=child["run_id"],
                )
                for p, child in pairs
            ]
            result_payload = DiscoveryResult(
                candidates=candidates,
                evidence=context["evidence"],
                dropped=context["dropped"],
                debate_rounds=context["debate_rounds"],
                missing=context["missing"] or ([] if candidates else ["No verified hypotheses survived"]),
            )
            flow.update(run, "SUCCEEDED", discovery=result_payload.model_dump(mode="json"))
            flow.event(
                run,
                "result",
                "supervisor",
                "Discover completed with separately validated hypotheses"
                if candidates
                else "Discover completed: no verified hypotheses survived",
                {
                    "validation_run_ids": [c.validation_run_id for c in candidates],
                    "missing": result_payload.missing,
                    "synthetic": False,
                },
            )
        except Exception as error:
            flow.update(
                run, "FAILED", error=f"Discover failed closed ({type(error).__name__}); no result fabricated"
            )
            flow.event(
                run,
                "error",
                "supervisor",
                "Discover failed; no unverified verdict published",
                {
                    "type": type(error).__name__,
                },
            )
