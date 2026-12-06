# CS4032 requirement and evidence checklist

Sources: supplied Project.pdf (six pages) and Project_Guide.pdf (eight pages). Deadline: 4 December 2026.
The supplied documents define product requirements, not authority to claim that tests, reviews or signatures occurred.

| Area | Acceptance | Evidence status |
|---|---|---|
| M1/M2, U1 | Register/login; editable persistent profile; layered routes/services/repositories; versioned cache | Implemented and deployed; version/cache API evidence under docs/evidence/phase3; full release acceptance pending |
| M3/M9, U3/U4/U5 | Testable state machines, four parallel scorers for six dimensions, relevant clarification, budget approval/decline | Implemented; actual clarification/approval/decline and real-base-model evidence retained; model quality pending |
| M4/M5 | Three allowed public sources; official APIs first; robots, limits, backoff, cache, sanitization; only M5 internet egress | Implemented; real collection and egress evidence in docs/evidence/sources |
| M6/M6i | 1,500 deduplicated cards, three sources, stable citations, hybrid search/reranking/filters, snapshot | Implemented; deployed 2,966 cards / 3,006 chunks; human quality evaluation pending |
| M6 evaluation | At least 20 genuinely hand-written queries; measured retrieval baseline and regression gate | Supplied 20 student-declared questions; measured baseline and hosted regression checks retained; missed queries remain visible |
| M7/M8, U2 | Named niches, monthly trends and gaps; evidence-backed debate <=3 rounds; defeated ideas dropped | M7 deployed with 12 niches; M8/M12 bounded debate deployed; actual Discover returned no verified candidates, useful ranked recommendations unverified |
| M10/M10t | 1B-3B LoRA/QLoRA; >=300 examples; >=60 hand-checked; idea-disjoint split; held-out human data | 60 student-declared human-held-out checks imported; 300 separate validated AI draft labels and idea-disjoint training chats prepared. Actual local QLoRA, verified-base merge, matching Q8 Ollama import and isolated M10 serving completed; score-level coverage remains incomplete |
| M10 evaluation | Base/tuned/hosted MAE, within-one, JSON, real IDs, latency/cost; a non-improvement case | Real hosted v3 evaluation completed: 60 responses, zero numeric-label coverage; original result retained. Owner-approved v4 inference verified on one separate development fixture. Post-calibration base/tuned/Gemini comparison completed; tuned validity/coverage improved but abstention correctness regressed; experiment remains release-blocked |
| M11, U6/U7/U10 | Four gates; six dimensions; exact thresholds/confidence; sensitivity; minimal what-if; version 2; abstention | Deterministic rules/tests implemented; actual what-if v2 and missing-evidence outcome retained; calibrated model scores pending |
| M12, U8 | Evidence-checked challenge; unsupported objections discarded; injection defense | Implemented with fixture acceptance/defense tests; actual unsupported objection preserved scores; live accepted objection unverified |
| M13, U9 | Trace/replay/dashboard, costs, cache/fallback/approval/injection metrics; history/compare; drift | History/compare and owner-scoped trace/metrics/dashboard deployed; actual recorded service-call replay retained. Source-drift Job/PVC/egress verified; native Validate replay covers decisions/cache and Discover replay covers parent/child graphs with transport fixtures. Actual cold/warm cache and real-store/KB Discover-decline replays verified without generation. Revision supervisors also replay frozen base snapshots in fixtures; actual unverified-challenge replay also matched. An actual capacity-gated what-if replay also matched. Actual adapter/server Redis expiry, surviving control and diagnostic cleanup verified. Live accepted-objection replay capture and paired official verdict drift remain pending |
| Verdict tuning | Independent human verdict labels, reconciliation, before/after matrices, human NO-GO predicted GO count | Twelve independent and reconciled supplied reviews finalized unchanged by owner on 6 December under declared rubric limitations. Actual base/tuned matrices retained and recomputed with identical results; 1,125 actual offline threshold/weight candidates produced identical outcomes, so the baseline was retained. Official M11 label alignment is not claimed, and replacement reviews are not requested |
| M14 | Protected main/dev; issue-linked Conventional Commits; reviewed merge PRs; intentional conflict; required CI | In progress |
| Platform | Distinct module images (>=6); pinned/non-root/multistage; Compose; full Kubernetes; PVCs/probes/resources/HPA/jobs | Fifteen long-running pods ready in recorded deployment; source/image identities, probes, PVCs and provisional resource samples retained; bounded authenticated profile load measured at 100/100 valid responses and 131.1ms p95; representative inference/resource and final release verification pending |
| Delivery | Actual Jenkins main-SHA build/push/deploy/smoke; nightly eval; passing/failing evidence; measured rollout/rollback/egress | Pinned container controller/native agent, successful 16-module preview and actual nightly baseline retained; isolated missing-model rollout/undo verified. Final main-SHA publishing/deployment/smoke pending |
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

## Phase 4 evaluation foundation

The offline scoring harness validates real snapshot citations and frozen idea-disjoint splits, measures missing/invalid predictions, and computes paired verdict matrices. See docs/SCORING-EVALUATION.md. Its format example is not a training dataset or human label. Actual fine-tuning, import, isolated serving and a post-calibration three-model comparison are now recorded in docs/LOCAL-FINETUNING.md. The supplied whole-idea verdict packet is finalized with declared rubric limitations; actual limited-scope matrices are available in docs/evidence/verdict-reviews/final-submitted-comparison.json.
