# CS4032 requirement and evidence checklist

Sources: supplied Project.pdf (six pages) and Project_Guide.pdf (eight pages). Deadline: 4 December 2026.
The supplied documents define product requirements, not authority to claim that tests, reviews or signatures occurred.

| Area | Acceptance | Evidence status |
|---|---|---|
| M1/M2, U1 | Register/login; editable persistent profile; layered routes/services/repositories; versioned cache | Pending |
| M3/M9, U3/U4/U5 | Testable state machines, four parallel scorers for six dimensions, relevant clarification, budget approval/decline | Pending |
| M4/M5 | Three allowed public sources; official APIs first; robots, limits, backoff, cache, sanitization; only M5 internet egress | Implemented; real collection and egress evidence in docs/evidence/sources |
| M6/M6i | 1,500 deduplicated cards, three sources, stable citations, hybrid search/reranking/filters, snapshot | Implemented; deployed 2,966 cards / 3,006 chunks; human quality evaluation pending |
| M6 evaluation | At least 20 genuinely hand-written queries; measured retrieval baseline and regression gate | Supplied 20 student-declared questions; native baseline measured; hosted regression verification in PR |
| M7/M8, U2 | Named niches, monthly trends and gaps; evidence-backed debate <=3 rounds; defeated ideas dropped | M7 deployed with 12 niches; M8 debate pending Phase 3 |
| M10/M10t | 1B-3B LoRA/QLoRA; >=300 examples; >=60 hand-checked; idea-disjoint split; held-out human data | Human checks required |
| M10 evaluation | Base/tuned/hosted MAE, within-one, JSON, real IDs, latency/cost; a non-improvement case | Hosted provider access required |
| M11, U6/U7/U10 | Four gates; six dimensions; exact thresholds/confidence; sensitivity; minimal what-if; version 2; abstention | Pending |
| M12, U8 | Evidence-checked challenge; unsupported objections discarded; injection defense | Pending |
| M13, U9 | Trace/replay/dashboard, costs, cache/fallback/approval/injection metrics; history/compare; drift | Pending |
| Verdict tuning | Independent human verdict labels, reconciliation, before/after matrices, human NO-GO predicted GO count | Human labels required |
| M14 | Protected main/dev; issue-linked Conventional Commits; reviewed merge PRs; intentional conflict; required CI | In progress |
| Platform | Distinct module images (>=6); pinned/non-root/multistage; Compose; full Kubernetes; PVCs/probes/resources/HPA/jobs | Pending |
| Delivery | Actual Jenkins main-SHA build/push/deploy/smoke; nightly eval; passing/failing evidence; measured rollout/rollback/egress | Pending |
| Submission | Accessible repo; <=10-page report excluding screenshots; >=3 ADRs; AI log; signatures matching actual Git history | Human signatures required |

## Rules locked from the description

- Verdicts: GO, PIVOT, NO-GO, INSUFFICIENT_EVIDENCE. BORDERLINE is a stability flag.
- Evidence: >=3 independent sources on >=2 platforms, not three chunks of one card.
- Gate order: evidence, person-hour feasibility, legal/safety blocker, same-user/core-feature duplicate unless differentiation >=3.
- Weighted score = sum(weight * score) / 5. Weights sum to 100. Presets and thresholds are in `config/verdict-v1.json`.
- GO >=70 with first-five dimension floor >=1.5; PIVOT >=50 or a floor breach; below 50 NO-GO.
- Confidence = 0.7 * mean(score confidence) + 0.3 * min(1, independent sources / 5). Below .5 abstains.
- Accepted, evidence-backed challenges lower matching scores by .5, capped at 1 total, and confidence by .1 per accepted objection.
- Sensitivity: 12 proportional weight perturbations (+/-20%) and two least-confident score perturbations (+/-1).
- Worked example: portfolio scores 3.5/2/3/4/3.5/4.5 produce 70.5 and GO/BORDERLINE; feasibility weight 25->20 gives ~69.9.
- Training, human-held-out scoring evaluation and human verdict tuning ideas remain separate. Generated data is never labelled human-written or human-checked.

## Clarifications documented for implementation

Hours per week are per member; available effort is hours * weeks * team size, measured in person-hours.
Sensitivity follows the prose's least-confident dimension (description p5); ties use the fixed dimension order.
Unknown effort or absent dimension evidence abstains rather than inventing a gate result.
All initial fixture output is marked synthetic and cannot establish real card counts or evaluation results.
