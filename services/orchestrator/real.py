"""Persisted Validate checkpoints; external facts are never replaced with fixtures."""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException

from services.orchestrator.cache import Cache, identity, key, without_fetch_time
from services.scorer.api import messages
from services.tools.policy import sanitize
from shared.contracts import DimensionScore, Evidence, IdeaInput, Profile, Verdict, VerdictInput
from shared.costs import observed_cost
from shared.revisions import ScoredEvaluation
from shared.runtime import Service
from shared.scoring import ROLES, ScoreReply, ScoreRequest, abstain, validate_scores

logger = logging.getLogger(__name__)


class ValidateWorkflow:
    def __init__(
        self,
        store: Service,
        verdict: Service,
        kb: Service,
        validators: Service,
        token_budget: int = 80000,
        hard_token_limit: int = 200000,
        cache: Cache | None = None,
        trace_sink: Service | None = None,
        hosted_fallback: bool = False,
    ):
        self.store, self.verdict, self.kb, self.validators = store, verdict, kb, validators
        self.token_budget, self.hard_token_limit = token_budget, hard_token_limit
        self.cache = cache
        self.trace_sink = trace_sink
        self.hosted_fallback = hosted_fallback

    def cached(
        self,
        run: dict[str, Any],
        stage: str,
        payload: dict[str, Any],
        profile: Profile,
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if self.cache is None:
            return None
        value = None
        if metadata:
            try:
                value = self.cache.get(key(stage, payload, profile, metadata))
            except Exception:
                pass  # An unavailable accelerator must not invent or block a result.
        self.event(
            run,
            "cache",
            "supervisor",
            f"{stage} cache {'hit' if value else 'miss'}",
            {"stage": stage, "hit": bool(value), "identity_available": metadata is not None},
        )
        return value

    def remember(
        self,
        stage: str,
        payload: dict[str, Any],
        profile: Profile,
        metadata: dict[str, Any] | None,
        value: dict[str, Any],
        ttl: int = 300,
    ) -> None:
        if self.cache is not None and metadata:
            try:
                self.cache.put(key(stage, payload, profile, metadata), value, ttl)
            except Exception:
                pass

    @staticmethod
    def reusable_scores(
        value: dict[str, Any], request: ScoreRequest, metadata: dict[str, Any]
    ) -> dict[str, Any] | None:
        try:
            replies = {role: ScoreReply.model_validate(value["agents"][role]) for role in ROLES}
            for role, reply in replies.items():
                validate_scores(request.model_copy(update={"role": role}), reply.scores)
                if reply.error or reply.fallback != "not_needed":
                    return None
                if any(
                    s.features.get("scoring_identity") != metadata["scores"]["scorer"] for s in reply.scores
                ):
                    return None
            return {
                "scores": [s.model_dump(mode="json") for role in ROLES for s in replies[role].scores],
                "agents": {
                    role: {
                        **reply.model_dump(mode="json"),
                        "attempts": 0,
                        "tokens_in": 0,
                        "tokens_out": 0,
                        "cost_usd": 0,
                        "cost_measured": True,
                        "cache_hit": True,
                    }
                    for role, reply in replies.items()
                },
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0,
                "cost_measured": True,
            }
        except (ValueError, KeyError, TypeError):
            return None

    def event(
        self, run: dict[str, Any], kind: str, agent: str, message: str, data: dict[str, Any] | None = None
    ) -> None:
        details = dict(data or {})
        if kind == "spend":
            details["cost_usd"] = observed_cost(details)
            details["cost_measured"] = details["cost_usd"] is not None
        saved = self.store.call(
            "POST",
            f"/runs/{run['run_id']}/events",
            {
                "kind": kind,
                "agent": agent,
                "message": message,
                "data": details,
            },
            {"user_id": run["user_id"]},
        )

        if self.trace_sink is None:
            return
        record = {
            "user_id": run["user_id"],
            "run_id": run["run_id"],
            "step_id": saved["sequence"],
            "agent": agent,
            "kind": "decision",
            "output": {"event_kind": kind},
        }
        if kind == "cache" and isinstance(details.get("hit"), bool):
            record["cache_hit"] = details["hit"]
            stage = details.get("stage")
            if stage in ("retrieval", "scores", "verdict"):
                record["output"]["stage"] = stage
        if kind == "approval":
            if details.get("approval") == "requested" and "approved" not in details:
                record["approval"] = "requested"
            elif type(details.get("approved")) is bool:
                record["approval"] = "approved" if details["approved"] else "declined"
        if details.get("injection_blocked") is True:
            record["injection_blocked"] = True
        if kind == "agent" and details.get("fallback") in ("used", "unavailable", "not_needed"):
            record["fallback"] = details["fallback"]
        try:
            self.trace_sink.call("POST", "/trace", record)
        except HTTPException as error:
            logger.warning("Trace sink unavailable for run %s (%s)", run["run_id"], error.status_code)

    def recorded_call(
        self, run: dict[str, Any], service: Service, tool: str, path: str, body: dict[str, Any]
    ) -> Any:
        started = time.perf_counter()
        error = None
        output = None
        try:
            output = service.call("POST", path, body)
            return output
        except HTTPException as failure:
            error = "timeout" if failure.status_code == 504 else "unavailable"
            raise
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            if self.trace_sink is not None:
                try:
                    saved = self.store.call(
                        "POST",
                        f"/runs/{run['run_id']}/events",
                        {
                            "kind": "tool",
                            "agent": tool,
                            "message": "Service call completed",
                            "data": {"latency_ms": elapsed, "error": error},
                        },
                        {"user_id": run["user_id"]},
                    )
                    trace_output = output
                    if tool == "validators" and isinstance(output, dict):
                        agents = output.get("agents", {})
                        for role, reply in agents.items():
                            for attempt in reply.get("call_history", []):
                                step = self.store.call(
                                    "POST",
                                    f"/runs/{run['run_id']}/events",
                                    {"kind": "agent", "agent": role, "message": "Model attempt recorded"},
                                    {"user_id": run["user_id"]},
                                )
                                self.trace_sink.call(
                                    "POST",
                                    "/trace",
                                    {
                                        "user_id": run["user_id"],
                                        "run_id": run["run_id"],
                                        "step_id": step["sequence"],
                                        "parent_step": saved["sequence"],
                                        "agent": role,
                                        "tool": "gemini" if attempt.get("provider") == "gemini" else "ollama",
                                        "kind": "llm_call",
                                        "input": {
                                            k: attempt[k]
                                            for k in ("messages", "parameters", "response_format")
                                        },
                                        "output": {
                                            "raw_response": attempt["raw_response"],
                                            "validation_error": attempt["error"],
                                        },
                                        "model": attempt["model"],
                                        "versions": {"prompt": attempt["prompt_version"]},
                                        "latency_ms": attempt["latency_ms"],
                                        "retries": attempt["attempt"] - 1,
                                    },
                                )
                        trace_output = {
                            **output,
                            "agents": {
                                role: {k: v for k, v in reply.items() if k != "call_history"}
                                for role, reply in agents.items()
                            },
                        }
                    if tool == "validators" and isinstance(output, dict):
                        for role, reply in output.get("agents", {}).items():
                            if reply.get("fallback") in ("used", "unavailable", "not_needed"):
                                self.event(
                                    run,
                                    "agent",
                                    role,
                                    "Scorer fallback decision recorded",
                                    {"fallback": reply["fallback"]},
                                )
                    record = {
                        "user_id": run["user_id"],
                        "run_id": run["run_id"],
                        "step_id": saved["sequence"],
                        "agent": tool,
                        "tool": tool,
                        "kind": "tool_call",
                        "latency_ms": elapsed,
                        "error": error,
                        "input": {"method": "POST", "path": path, "body": body, "params": None},
                        "output": trace_output,
                    }
                    if isinstance(output, dict):
                        if (cost := observed_cost(output)) is not None:
                            record["cost_usd"] = cost
                        for field in ("tokens_in", "tokens_out"):
                            measured = output.get(field)
                            if type(measured) is int and measured >= 0:
                                record[field] = measured
                    self.trace_sink.call("POST", "/trace", record)
                except HTTPException as failure:
                    logger.warning(
                        "Call trace unavailable for run %s (%s)", run["run_id"], failure.status_code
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
            run,
            kind,
            "supervisor",
            prompt["message"],
            {
                **{k: v for k, v in pending.items() if k != "context"},
                **({"approval": "requested"} if kind == "approval" else {}),
            },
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
                self.event(
                    run,
                    "approval",
                    "supervisor",
                    "Approval declined; no model call was made",
                    {"approved": False},
                )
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
                self.event(
                    run,
                    "error",
                    "input-guard",
                    "Model-directed idea instructions rejected",
                    {"injection_blocked": True},
                )
                raise ValueError("Remove model-directed instructions from the idea before validating")
            profile = Profile.model_validate(run["input"]["profile"])
            metadata = identity(self.kb, self.validators, self.verdict) if self.cache is not None else None
            if metadata and context.get("snapshot") and context["snapshot"] != metadata["kb"]["snapshot"]:
                context.pop("evidence", None)
            if "evidence" not in context:
                self.event(run, "tool", "retriever", "Retrieving real source evidence")
                query = {"question": f"{idea.title} {idea.text} {idea.target_customer or ''}", "limit": 8}
                found = self.cached(run, "retrieval", query, profile, metadata)
                if found is not None:
                    try:
                        if not metadata or found["snapshot"] != metadata["kb"]["snapshot"]:
                            raise ValueError("Stale cache")
                        records = [Evidence.model_validate(e) for e in found["evidence"]]
                        if any(e.synthetic for e in records):
                            raise ValueError("Synthetic cache")
                    except (ValueError, KeyError, TypeError):
                        found = None
                if found is None:
                    found = self.recorded_call(run, self.kb, "kb", "/search", query)
                    if metadata and found.get("snapshot") == metadata["kb"]["snapshot"]:
                        self.remember("retrieval", query, profile, metadata, found)
                context["snapshot"] = found.get("snapshot")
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
            score_payload = without_fetch_time(request.model_dump(mode="json"))
            cached_scores = (
                self.cached(run, "scores", score_payload, profile, metadata) if needs_model else None
            )
            reused = (
                self.reusable_scores(cached_scores, request, metadata) if cached_scores and metadata else None
            )
            if cached_scores and reused is None:
                self.event(
                    run,
                    "cache",
                    "supervisor",
                    "Invalid scorer cache discarded",
                    {"stage": "scores", "hit": False},
                )
            reservation = (
                sum(
                    (4 if self.hosted_fallback else 2)
                    * (
                        sum(
                            len(m["content"].encode("utf-8"))
                            for m in messages(request.model_copy(update={"role": role}))
                        )
                        + 700
                    )
                    for role in ROLES
                )
                if needs_model and reused is None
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
                if reused is None:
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
                    result = self.recorded_call(
                        run, self.validators, "validators", "/validate", request.model_dump(mode="json")
                    )
                else:
                    result = reused
                scores = [DimensionScore.model_validate(s) for s in result["scores"]]
                for role, dimensions in ROLES.items():
                    validate_scores(
                        request.model_copy(update={"role": role}),
                        [s for s in scores if s.dimension in dimensions],
                    )
                    self.event(run, "agent", role, "Scoring agent finished", result["agents"][role])
                if result["tokens_in"] + result["tokens_out"] > reservation:
                    raise ValueError("Reported model use exceeds the reserved hard bound")
                if (
                    reused is None
                    and metadata
                    and self.reusable_scores(result, request, metadata) is not None
                ):
                    self.remember("scores", score_payload, profile, metadata, result)
                self.event(
                    run,
                    "spend",
                    "supervisor",
                    "Cached scores reused without model spend" if reused else "Scoring model usage recorded",
                    {
                        "tokens_in": result["tokens_in"],
                        "tokens_out": result["tokens_out"],
                        "cost_usd": result["cost_usd"],
                        "cost_measured": result.get("cost_measured", False),
                        "hosted_provider_configured": self.hosted_fallback,
                        "hosted_fallback_used": any(
                            a.get("fallback") == "used" for a in result["agents"].values()
                        ),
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
            cacheable_verdict = (
                not needs_model
                or reused is not None
                or (metadata is not None and self.reusable_scores(result, request, metadata) is not None)
            )
            verdict_payload = without_fetch_time(
                value.model_dump(mode="json", exclude={"idea_id", "version", "run_id"})
            )
            prior = (
                self.cached(run, "verdict", verdict_payload, profile, metadata)
                if cacheable_verdict and not run["input"].get("origin")
                else None
            )
            verdict = None
            if prior:
                try:
                    verdict = Verdict.model_validate(
                        {
                            **prior,
                            "idea_id": run["idea_id"],
                            "version": run["version"],
                            "run_id": run["run_id"],
                            "evidence": value.model_dump(mode="json")["evidence"],
                        }
                    )
                    if (
                        verdict.scores != value.scores
                        or not metadata
                        or any(
                            verdict.versions.get(k) != metadata["policy"][k]
                            for k in ("config_digest", "code_digest")
                        )
                    ):
                        verdict = None
                except (ValueError, KeyError, TypeError):
                    verdict = None
            if verdict is None:
                verdict = Verdict.model_validate(
                    self.recorded_call(
                        run, self.verdict, "verdict", "/verdict", value.model_dump(mode="json")
                    )
                )
                if (
                    cacheable_verdict
                    and metadata
                    and all(
                        verdict.versions.get(k) == metadata["policy"][k]
                        for k in ("config_digest", "code_digest")
                    )
                ):
                    self.remember(
                        "verdict",
                        verdict_payload,
                        profile,
                        metadata,
                        verdict.model_dump(mode="json"),
                        ttl=600,
                    )
            snapshot = ScoredEvaluation(idea=idea, input=value, original_scores=value.scores)
            self.update(
                run,
                "SUCCEEDED",
                result=verdict.model_dump(mode="json"),
                evaluation=snapshot.model_dump(mode="json"),
            )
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
