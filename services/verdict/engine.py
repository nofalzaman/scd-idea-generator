"""Hard gates, weighted decisions, sensitivity and constrained minimal what-if."""

import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import Field, model_validator
from scipy.optimize import linprog

from shared.contracts import (
    Contract,
    Decision,
    Dimension,
    DimensionScore,
    GateResult,
    Goal,
    SensitivityCase,
    Verdict,
    VerdictInput,
)

DIMENSIONS = tuple(Dimension)
FIRST_FIVE = DIMENSIONS[:5]
GATES = ("evidence", "feasibility", "risk", "duplicate")


class Thresholds(Contract):
    T_go: float = Field(ge=0, le=100, allow_inf_nan=False)
    T_no: float = Field(ge=0, le=100, allow_inf_nan=False)
    floor: float = Field(ge=0, le=5, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered(self) -> "Thresholds":
        if self.T_no > self.T_go:
            raise ValueError("T_no cannot exceed T_go")
        return self


class EngineConfig(Contract):
    version: str
    weights_version: str
    rubrics_version: str
    thresholds: Thresholds
    weights: dict[Goal, dict[Dimension, float]]

    @model_validator(mode="after")
    def exact_weights(self) -> "EngineConfig":
        if set(self.weights) != set(Goal):
            raise ValueError("Configure every profile goal")
        for weights in self.weights.values():
            if set(weights) != set(DIMENSIONS):
                raise ValueError("Configure exactly six dimension weights")
            if any(not math.isfinite(w) or w < 0 for w in weights.values()):
                raise ValueError("Weights must be finite and nonnegative")
            if not math.isclose(sum(weights.values()), 100, abs_tol=1e-8):
                raise ValueError("Weights must sum to 100")
        return self


def load_config(path: Path | None = None) -> EngineConfig:
    path = path or Path(__file__).resolve().parents[2] / "config/verdict-v1.json"
    return EngineConfig.model_validate_json(path.read_text(encoding="utf-8"))


def weight_variants(weights: dict[Dimension, float]) -> list[tuple[str, float, dict[Dimension, float]]]:
    variants = []
    for dimension in DIMENSIONS:
        for delta in (-0.2, 0.2):
            updated = dict(weights)
            target = min(100, weights[dimension] * (1 + delta))
            remainder = 100 - weights[dimension]
            if remainder:
                for other in DIMENSIONS:
                    if other != dimension:
                        updated[other] -= (target - weights[dimension]) * weights[other] / remainder
                updated[dimension] = target
            variants.append((f"weight.{dimension}", delta, updated))
    return variants


class Engine:
    def __init__(self, config: EngineConfig | None = None):
        self.config = config or load_config()

    def gates(
        self, value: VerdictInput, scores: dict[Dimension, float]
    ) -> tuple[dict[str, GateResult], Decision | None]:
        result = {key: GateResult(status="not_checked", reason="Earlier gate has priority") for key in GATES}
        sources = {e.independent_source for e in value.evidence if e.independent_source}
        platforms = {e.source for e in value.evidence if e.source}
        if len(sources) < 3 or len(platforms) < 2:
            result["evidence"] = GateResult(
                status="fail",
                reason=(
                    f"Need 3 independent sources and 2 platforms; have {len(sources)} and {len(platforms)}"
                ),
            )
            return result, Decision.INSUFFICIENT
        result["evidence"] = GateResult(
            status="pass", reason=f"{len(sources)} independent sources across {len(platforms)} platforms"
        )
        hours = value.facts.estimated_hours
        if hours is None:
            result["feasibility"] = GateResult(
                status="unknown", reason="Missing evidence-backed effort estimate"
            )
            return result, Decision.INSUFFICIENT
        available = value.profile.available_hours
        if hours > available:
            result["feasibility"] = GateResult(
                status="fail",
                reason=f"Need {hours:g} person-hours; available {available:g}; gap {hours - available:g}",
            )
            return result, Decision.NO_GO
        result["feasibility"] = GateResult(
            status="pass", reason=f"{hours:g} estimated person-hours fit {available:g} available"
        )
        if value.facts.legal_safety_blocker:
            result["risk"] = GateResult(status="fail", reason=value.facts.legal_safety_blocker)
            return result, Decision.NO_GO
        result["risk"] = GateResult(status="pass", reason="No identified legal or safety blocker")
        if value.facts.duplicate_product:
            differentiation = scores.get(Dimension.DIFFERENTIATION)
            if differentiation is None:
                result["duplicate"] = GateResult(
                    status="unknown", reason="Duplicate found but differentiation score is unsupported"
                )
                return result, Decision.INSUFFICIENT
            if differentiation < 3:
                result["duplicate"] = GateResult(
                    status="fail",
                    reason=(
                        f"Same-user/core-feature duplicate: {value.facts.duplicate_product}; "
                        "differentiation below 3"
                    ),
                )
                return result, Decision.NO_GO
        result["duplicate"] = GateResult(
            status="pass", reason="No matching clone, or evidence-backed differentiation >=3"
        )
        return result, None

    def confidence(self, value: VerdictInput) -> float:
        mean = sum(s.confidence for s in value.scores) / 6
        sources = len({e.independent_source for e in value.evidence if e.independent_source})
        return min(1, 0.7 * mean + 0.3 * min(1, sources / 5))

    @staticmethod
    def weighted(scores: dict[Dimension, float], weights: dict[Dimension, float]) -> float:
        return sum(weights[d] * scores[d] for d in DIMENSIONS) / 5

    def decision(
        self, value: VerdictInput, scores: dict[Dimension, float], weights: dict[Dimension, float]
    ) -> Decision:
        _, blocked = self.gates(value, scores)
        if blocked:
            return blocked
        if set(scores) != set(DIMENSIONS) or self.confidence(value) < self.config.thresholds.confidence:
            return Decision.INSUFFICIENT
        total = self.weighted(scores, weights)
        thresholds = self.config.thresholds
        if total < thresholds.T_no:
            return Decision.NO_GO
        if total < thresholds.T_go or any(scores[d] < thresholds.floor for d in FIRST_FIVE):
            return Decision.PIVOT
        return Decision.GO

    def sensitivity(
        self, value: VerdictInput, scores: dict[Dimension, float], weights: dict[Dimension, float]
    ) -> list[SensitivityCase]:
        cases = []
        for parameter, delta, updated in weight_variants(weights):
            cases.append(
                SensitivityCase(
                    parameter=parameter,
                    delta=delta,
                    score=self.weighted(scores, updated),
                    verdict=self.decision(value, scores, updated),
                )
            )
        least = min(value.scores, key=lambda s: (s.confidence, DIMENSIONS.index(s.dimension))).dimension
        for delta in (-1.0, 1.0):
            updated_scores = {**scores, least: max(0, min(5, scores[least] + delta))}
            cases.append(
                SensitivityCase(
                    parameter=f"score.{least}",
                    delta=delta,
                    score=self.weighted(updated_scores, weights),
                    verdict=self.decision(value, updated_scores, weights),
                )
            )
        return cases

    def whatif(
        self,
        value: VerdictInput,
        scores: dict[Dimension, float],
        weights: dict[Dimension, float],
        stable: bool,
    ) -> list[dict[str, Any]]:
        """Minimize total upward score change; suggestions are hypotheses, never new observations."""
        if self.confidence(value) < self.config.thresholds.confidence:
            return [
                {"change": "Collect stronger independent evidence and rescore", "requires_new_evidence": True}
            ]
        least = min(value.scores, key=lambda s: (s.confidence, DIMENSIONS.index(s.dimension))).dimension
        bounds = [
            (max(scores[d], self.config.thresholds.floor if d in FIRST_FIVE else 0), 5.0) for d in DIMENSIONS
        ]
        if value.facts.duplicate_product:
            i = DIMENSIONS.index(Dimension.DIFFERENTIATION)
            bounds[i] = (
                max(bounds[i][0], 4.0 if stable and least == Dimension.DIFFERENTIATION else 3.0),
                5.0,
            )
        vectors = [weights] + ([v[2] for v in weight_variants(weights)] if stable else [])
        constraints = [[-w[d] for d in DIMENSIONS] for w in vectors]
        limits = [-5 * self.config.thresholds.T_go] * len(vectors)
        # The least-confident score perturbation clips at zero. Solve both linear regions.
        regions = (False, True) if stable and least == Dimension.LEARNING else (True,)
        candidates: list[tuple[float, list[float]]] = []
        for high in regions:
            current_bounds = list(bounds)
            current_a = [list(row) for row in constraints]
            current_b = list(limits)
            if stable:
                i = DIMENSIONS.index(least)
                low, upper = current_bounds[i]
                if high:
                    low = max(low, 1 + self.config.thresholds.floor if least in FIRST_FIVE else 1)
                    current_a.append([-weights[d] for d in DIMENSIONS])
                    current_b.append(-5 * self.config.thresholds.T_go - weights[least])
                else:
                    upper = min(upper, 1.0)
                    current_a.append([0 if d == least else -weights[d] for d in DIMENSIONS])
                    current_b.append(-5 * self.config.thresholds.T_go)
                if low > upper:
                    continue
                current_bounds[i] = (low, upper)
            solution = linprog(
                [1.0] * 6, A_ub=current_a, b_ub=current_b, bounds=current_bounds, method="highs"
            )
            if solution.success:
                adjusted = [min(5.0, math.ceil(float(x) * 1e8) / 1e8) for x in solution.x]
                candidates.append((sum(adjusted), adjusted))
        if not candidates:
            return [
                {
                    "change": (
                        "Change scope/profile or gather new evidence; "
                        "score improvements alone cannot reach the target"
                    ),
                    "requires_new_evidence": True,
                }
            ]
        _, adjusted = min(candidates, key=lambda item: (item[0], item[1]))
        changed = {d: s for d, s in zip(DIMENSIONS, adjusted, strict=True) if s > scores[d] + 1e-7}
        if not changed:
            return []
        hypothetical = dict(zip(DIMENSIONS, adjusted, strict=True))
        target = self.decision(value, hypothetical, weights)
        if target != Decision.GO or (
            stable and any(c.verdict != Decision.GO for c in self.sensitivity(value, hypothetical, weights))
        ):
            return [
                {
                    "change": "Collect new evidence and rerun; no verified numerical suggestion",
                    "requires_new_evidence": True,
                }
            ]
        return [
            {
                "change": "Improve the evidence-backed dimensions shown, then rerun scorers",
                "dimension_targets": changed,
                "total_score_improvement": sum(adjusted) - sum(scores.values()),
                "new_score": self.weighted(hypothetical, weights),
                "new_verdict": target,
                "target_stability": "STABLE" if stable else "ANY",
                "requires_new_evidence": True,
                "method": "minimum L1 upward change, linear constraints, 1e-8 rounding",
            }
        ]

    def evaluate(self, value: VerdictInput) -> Verdict:
        weights = self.config.weights[value.profile.goal]
        scores = {s.dimension: s.score for s in value.scores if s.score is not None}
        gates, blocked = self.gates(value, scores)
        missing = [d.value for d in DIMENSIONS if d not in scores]
        missing += [
            g.reason
            for g in gates.values()
            if g.status in ("fail", "unknown") and blocked == Decision.INSUFFICIENT
        ]
        confidence = self.confidence(value)
        if confidence < self.config.thresholds.confidence:
            missing.append(
                f"Overall confidence {confidence:.3f} is below {self.config.thresholds.confidence:g}"
            )
        decision = self.decision(value, scores, weights)
        total = self.weighted(scores, weights) if not blocked and not missing else None
        cases = self.sensitivity(value, scores, weights) if total is not None else []
        flips = [c for c in cases if c.verdict != decision]
        weakest = min(scores, key=lambda d: (scores[d], DIMENSIONS.index(d))) if scores else None
        breached = [d for d in FIRST_FIVE if d in scores and scores[d] < self.config.thresholds.floor]
        if breached:
            weakest = min(breached, key=lambda d: scores[d])
        suggestions: list[dict[str, Any]] = []
        if gates["feasibility"].status == "fail":
            suggestions = [
                {
                    "change": "Reduce scope or increase available person-hours",
                    "estimated_hours": value.facts.estimated_hours,
                    "available_hours": value.profile.available_hours,
                    "requires_rescore": True,
                }
            ]
        elif gates["risk"].status == "fail":
            suggestions = [
                {
                    "change": "Resolve the named legal/safety blocker before reconsidering",
                    "blocker": value.facts.legal_safety_blocker,
                }
            ]
        elif blocked == Decision.INSUFFICIENT or missing:
            suggestions = [{"change": "Collect the missing evidence before a decision", "missing": missing}]
        elif len(scores) == 6 and (decision != Decision.GO or flips):
            suggestions = self.whatif(value, scores, weights, stable=decision == Decision.GO)
        reason = next(
            (f"{key}: {g.reason}" for key, g in gates.items() if g.status in ("fail", "unknown")), ""
        )
        if not reason:
            reason = "; ".join(missing) or f"Weighted score {total:.2f}; weakest dimension {weakest}"
        return Verdict(
            idea_id=value.idea_id,
            version=value.version,
            run_id=value.run_id,
            verdict=decision,
            stability="BORDERLINE" if flips else "STABLE",
            score=total,
            confidence=confidence,
            gates=gates,
            weights=weights,
            thresholds=self.config.thresholds.model_dump(),
            scores=value.scores,
            evidence=value.evidence,
            weakest_dimension=weakest,
            missing=missing,
            explanation=reason,
            sensitivity=cases,
            what_would_make_go=suggestions,
            versions={
                "engine": self.config.version,
                "rubrics": self.config.rubrics_version,
                "profile_weights": self.config.weights_version,
                "profile": str(value.profile.version),
            },
            synthetic=any(e.synthetic for e in value.evidence),
        )


def apply_challenges(value: VerdictInput, objections: list[dict[str, Any]]) -> VerdictInput:
    """Reapply the complete accepted-objection set to original scores, idempotently by objection ID."""
    accepted: dict[str, dict[str, Any]] = {}
    known = {e.evidence_id for e in value.evidence}
    for objection in objections:
        if not objection.get("supported"):
            continue
        identity = str(objection["id"])
        if identity in accepted and accepted[identity] != objection:
            raise ValueError("Conflicting objection IDs")
        ids = set(objection.get("evidence_ids", []))
        if not ids or not ids <= known:
            raise ValueError("Accepted objection lacks real evidence")
        Dimension(objection["dimension"])
        accepted[identity] = objection
    counts: dict[Dimension, int] = defaultdict(int)
    for item in accepted.values():
        counts[Dimension(item["dimension"])] += 1
    revised: list[DimensionScore] = []
    for score in value.scores:
        count = counts[score.dimension]
        data = score.model_dump()
        if score.score is not None and count:
            data.update(
                score=max(0, score.score - min(1.0, 0.5 * count)),
                confidence=max(0, score.confidence - 0.1 * count),
            )
        revised.append(DimensionScore.model_validate(data))
    return VerdictInput.model_validate({**value.model_dump(), "scores": revised})
