# AI assistance

| Date | Tool | Work requested | Actual involvement | Student review |
|---|---|---|---|---|
| 2026-11-30 | Codex | Implement supplied plan against both PDFs | Requirements extraction, initial repository/contracts and automated tests; subsequent code and platform work attributed to the relevant authorized account | Pending manual review by Aoun and Nofal |

Account attribution records the authorized workstream, not a claim that a student manually typed AI-generated code.
Automated cross-account reviews must state they are AI-assisted. They do not replace the final human review,
human labels, actual effort declarations or signatures. No evaluation measurement may be filled from an expectation.

2026-11-30: Codex implemented M11 under Aoun's account, including numerical what-if and 37 passing native tests. The example output is explicitly synthetic; it is not a model-quality measurement or human verdict label.

2026-11-30: Codex implemented M1/M2 under Aoun's account: versioned migrations, repositories/services/routes, session authentication, profile snapshots, event ownership and stream reconnect. 45 native tests and strict types across 17 modules passed. HTTP tests used local loopback and an explicitly recorded workflow fixture; actual Kubernetes execution remains separate.

2026-11-30: Codex implemented Nofal's explicit fixture workflow, module images, local secrets/bootstrap and Calico manifests. 48 native tests passed. Actual committed images 3923255b6b43ac11af052c15a786301301e13e3f passed Kubernetes and Compose API smoke checks. Evidence is under docs/evidence/platform; all results are labelled synthetic and idle observations are not final load-resource measurements.

2026-11-30: Codex implemented Aoun's initial student UI (authentication, editable profiles, Validate, cited verdicts, event activity and history) and generated its TypeScript client from shared JSON Schemas. Five recorded component tests, production build and formatting passed; native backend tests pass with explicit run/evidence response schemas. Browser automation could not obtain origin approval after two timeouts; appearance requires manual verification. Discover/challenge/what-if application/comparison remain later capabilities, not falsely complete UI scenarios.

2026-11-30: Nofal confirmed in chat that the local UI's appearance looked right. This is a manual appearance check, not a claim that all U1-U10 scenarios or the real-model evaluation have been manually completed.

- Nofal: AI-assisted UI container, same-origin reverse proxy and restricted Kubernetes UI-to-gateway policy. User confirmed development preview appearance; full scenario execution and human code review remain separate.

2026-11-30: Nofal source-access foundation: AI-assisted fixed public source operation schemas and HTML sanitization with adversarial unit tests. This foundation does not yet fetch live sources or claim ingestion totals. Source instructions remain untrusted even when the heuristic detector does not flag them.

2026-11-30: Nofal: AI-assisted M4/M5 implementation, live public collection through authenticated M5, robots wildcard handling, cached/rate-limited requests, source sanitization, daily schedule and Kubernetes source policies. The actual snapshot contains 2,963 public records (2,839 GitHub, 109 Hacker News, 15 YC); two unavailable YC pages are recorded. These source listings do not establish demand or a human-query retrieval benchmark.

2026-11-30: Aoun: AI-assisted M6/M6i SQL-backed index, offline CPU ONNX embedding, URL/text deduplication, stable content-addressed citations, dense/BM25 RRF with feature reranking, filters and human-query evaluation harness. Native ingestion measured 2,963 real cards and 3,003 chunks across three source platforms, with a fixed 384-dimensional artifact digest. Batch size was reduced to 16 after observing excessive memory with the default batch. Three AI-generated smoke queries are explicitly not a human benchmark. The 20-row worksheet remains FILL; no human retrieval scores are claimed.

2026-11-30: Aoun: AI-assisted M7 deterministic embedding clusters, keyword-derived niche names, monthly source-record cohorts, source/annotation coverage gaps and unverified tag-combination hypotheses. Native analysis assigned all 2,963 source cards to twelve niches. Monthly cohorts are not presented as market growth, and missing metadata/sample combinations are not evidence of customer demand.

2026-11-30: Nofal: AI-assisted offline model image (pinned revision and verified artifact hash), M6i snapshot validation/job, M6/M7 Kubernetes/Compose wiring, separate non-ready ingestion service and constrained network edges. Offline inference was actually tested with Docker networking disabled. Required human retrieval evaluation is not substituted by native smoke checks.

2026-11-30: Aoun Phase 2 PDF conformance: publication-date and named-niche filters, snapshot-validated M7 assignments, version/month-aware activity classifications, strict no-drop retrieval gate and nonblocking index refresh. Real-snapshot niche filtering was exercised; human retrieval scores remain FILL until the worksheet arrives.

2026-11-30: Nofal Phase 2 PDF conformance: known model-directed commands and role wrappers are removed, including from legacy cached payloads. All source text remains untrusted. Source failures are isolated across platforms; the committed corpus was automatically checked with the updated sanitizer, not human-reviewed or relabelled as human data.

2026-12-01: Nofal: AI-assisted final Phase 2 deployment and real API smoke checks, strict missing-human-data release gate, reproducible operator smoke script and evidence. Deployed 2,966 cards / 3,006 chunks and twelve niches. Startup scheduled-job failures are disclosed; successful ready-state re-ingestion reused all embeddings. No human benchmark/sign-off is claimed.

2026-12-01: Aoun: imported the studentsÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢ twenty declared-human questions, normalized only the authorship spelling and applied the user-approved removal of Amplitude from q06 gold cards. AI checked IDs against the corpus and ran the actual baseline; questions were not generated or rewritten. The report preserves retrieval misses and does not claim independent human sign-off.

2026-12-01: Nofal: AI-assisted Phase 3 Validate/scoring foundation with persisted pauses, four actual parallel roles, finite local-model calls, ID/excerpt checks and abstention. Native real base-model testing exposed copied rubric reasons; the diagnostic is retained and guardrails strengthened. This is not fine-tuned or calibrated model evidence; hosted fallback remains unavailable and full UI/Discover/cluster acceptance remains pending.

2026-12-01: Aoun: AI-assisted student clarification/approval interface, optional customer/effort intake and session-bound gateway decisions. Ownership/forgery tests and authenticated native state-machine round trips use labelled transport fixtures; no model-quality, browser appearance or cluster result is inferred from them.

2026-12-01: Nofal: built twelve SHA-tagged module images and deployed real Validate on the local minikube cluster. Actual private-model/public-egress tests and authenticated UI-proxy clarification/decline/approval runs are recorded. The approved run correctly returned insufficient evidence; no tuned model or quality pass is claimed. A temporary one-token test allowance was restored to 80,000. Browser screenshots remain manual work.

2026-12-01: Aoun: AI-assisted repair of browser idempotency IDs (68 characters versus PostgreSQL varchar(60)). New run IDs are bounded to 60 while session hashes remain full SHA-256; existing native SQLite retry IDs remain reusable. Tests assert the ORM column limit, repeat/conflict behaviour and native compatibility. Nofal separately reproduces/verifies the real UI-proxy/PostgreSQL path; no model-quality inference is made.

2026-12-01: Nofal: AI-assisted reproduction and deployed verification of the browser idempotency/PostgreSQL length defect. Rebuilt and rolled out only the store image from AounÃƒÂ¢Ã¢â€šÂ¬Ã¢â€žÂ¢s committed fix; saved before/after request evidence and added the actual browser header to future smoke checks. No credentials or model-quality claims are included.

2026-12-01: Nofal: repaired UI package availability while keeping the patched nginx minimum and required image scan. Alpine package revisions change; the former exact 1.30.8-r0 pin became unavailable. The base digest remains fixed and nginx must be at least 1.30.8, consistent with upstream security advisories (https://nginx.org/en/security_advisories.html). Later Alpine security revisions are accepted; builds still fail if that minimum is unavailable. This does not claim bit-for-bit reproducibility of live package repositories.

2026-12-01: Nofal: AI-assisted bounded local-model operations for evidence-attributed hypotheses and claim judgements, never verdicts. Ten new provider-fixture tests exercise exact attribution, invalid output, timeouts, missing claims, synthetic/unknown references, context bounds and instruction sanitization. Full native suite: 146 passed. Exact excerpts establish attribution, not semantic truth; model judge accuracy and Discover orchestration remain unverified and undeployed.
2026-12-01: Aoun: AI-assisted typed Discover result contracts and additive migration 002. Candidate links require terminal, same-owner Validate runs with matching idea and profile snapshots. Native upgrade/ownership tests and the full 143-test Python suite passed. This is storage preparation; ideation, debate, UI integration and cluster migration remain pending. No independent human review or complete Discover run is claimed.
2026-12-01: Nofal: AI-assisted retention of accepted clarification values and explicit budget approvals in owner-scoped run events. Regression tests cover checkpoint clearing and stale duplicate resumes. Transport fixtures verify state and event behaviour only; they do not establish model quality or human review.

2026-12-01: Nofal: executed the adapter against actual local llama3.2:3b with one real public source and an artificial profile. It returned three attributed hypotheses in one attempt (271 input / 461 output reported tokens). The captured diagnostic is not a demand study or held-out quality benchmark. The complete Discover supervisor is not deployed.

2026-12-01: Nofal: the actual local base-model critique diagnostic exhausted both attempts without a valid attributed judgement. Its failure is retained alongside the successful ideation diagnostic; no guard was relaxed and no claim was marked verified.

2026-12-01: Nofal: AI-assisted separate M8/M12 services and module Dockerfiles. One bounded three-role round requires a pre-reserved allowance; attributed contradictions drop proposals, while unverified premises are withheld with missing-evidence reasons. Six new service-fixture tests passed. No integrated supervisor, cluster deployment, held-out semantic accuracy or complete Discover scenario is claimed.

2026-12-01: Nofal: the first M8/M12 hosted scan run failed downloading the upstream Trivy database (mirror HTTP 429), while both module images built locally. Added the official GHCR/ECR/mirror fallback list and limited concurrent image jobs to four; CRITICAL findings and unavailable scans still fail the gate. Reference: https://trivy.dev/docs/dev/docs/configuration/db/ .

2026-12-01: Nofal: AI-assisted persisted Discover parent/child state machine, aggregate model reservations and linked event propagation. Six new native tests cover resumed children, decisions, missing evidence, forged references and budget limits. Fixture decisions test state transitions only. No cluster Discover acceptance or real GO quality claim is made.
2026-12-01: Nofal: the manifest validator release download failed with GitHub HTTP 618 before validation. Added bounded retries and connection/request timeouts to both official downloads; checksum verification and strict object validation remain mandatory. No failed check was overridden.

2026-12-01: Nofal: AI-assisted M8/M12 cluster and Compose wiring, authenticated backend readiness capability and least-privilege internal routes. Four native capability/policy tests and client-side manifest rendering passed. Actual database backup, compatible-reader rollout, migration and deployed acceptance are pending; no deployment is inferred from YAML.
2026-12-01: Aoun: AI-assisted Discover intake, ranked saved child validations, missing/declined-result handling, backend readiness gating and owner-scoped search history links. Twelve UI tests and five new native interface tests passed; fixture outcomes are not model-quality evidence. Browser appearance and actual cluster execution are verified separately by Nofal/manual evidence.

2026-12-01: Nofal: actually deployed Discover after a private pre-migration backup and compatible-reader rollout, captured approval decline/completion, retry/history checks, internal/blocked TCP routes and restored 80,000-token settings. The approved search produced no verified candidates; the gap-analyst limitation is retained. Manual browser evidence and full U1-U10/model evaluation remain pending; no credentials, dump, fabricated GO or human sign-off was committed.

2026-12-01: Aoun: added the four student-provided Discover screenshots without image edits. Captions distinguish completed activity and honest missing-evidence/history outcomes from live-stream timing, positive recommendations or model-quality claims.

2026-12-01: Aoun: AI-assisted immutable scoring-snapshot table/migration 003 and typed revision requests. What-if accepts edited idea inputs, never client scores; challenge lineage preserves the original profile/evidence. Ten new ownership, snapshot immutability, version/idempotency and identifier tests passed. Earlier full native suite: 184 passed before the three additional identifier cases. No deployed revision/model-quality result is inferred from these fixture tests.

2026-12-01: Aoun: implemented concrete what-if editing, citation-selected challenges, saved-version selection and six-dimension comparison with abstentions retained. The UI never submits score targets as actual scores. Fifteen component tests cover edited input, missing-score comparison and challenge citation selection. Added actual M11 configuration/code identity to published verdicts for cache invalidation. These are implementation/fixture checks, not tuned-model or manual screenshot claims.

2026-12-01: Nofal: implemented bounded evidence-relevant challenge checks and idempotent M11 adjustments, saved effective scoring inputs, and TTL Redis retrieval/score/verdict caches bound to profile, corpus, model, prompt/rubric and policy identities. Cached model usage is recorded as zero; what-if always reruns M11. Fourteen new cache/challenge fixtures plus the model-change test pass. Full Windows suite reported 203 passed but emitted a native access-violation diagnostic; hosted Linux CI remains the clean verification requirement. No actual cluster revision/model-quality result is inferred yet.

2026-12-01: Aoun: AI-assisted scoring evaluation contracts, idea-disjoint partitioning, missing/invalid-response-aware metrics and paired verdict matrices. Fifteen tests use synthetic unit-test labels explicitly; no human label, training run or model-comparison result is claimed. Three student-provided version screenshots are preserved unedited. Actual human scoring/verdict review and provider access remain pending.

2026-12-02: Aoun: AI-assisted M13 persistent trace, owner-scoped internal API/metrics and network-free recorded-call replay foundation. Eleven native tests use explicit synthetic trace fixtures. Live instrumentation, M1 proxy/dashboard, drift reports and Nofal's container/platform execution remain pending; no live trace/model replay is claimed. Added exact challenge/cache screenshot steps and an explicitly illustrative human-label example without marking it actually reviewed.

2026-12-03: Nofal and Aoun: AI-assisted Gemini M5 integration and resumable held-out benchmark. Project owner explicitly authorized exporting reviewed idea/profile/public-evidence inputs; human labels stay local. Cross-account review is AI-assisted, not independent human sign-off. Tests verify cached response reuse and exclusion of labels from outgoing requests. Hosted accuracy is reported only after actual run completion, with missing outputs retained and unknown billing left null.

2026-12-03: Aoun and Nofal: AI-assisted drift reporting, fixed-case verdict-shift comparison, post-ingestion persistence and isolated CronJob delivery. Ten drift and four delivery fixtures pass; Nofal ran the real source-only Job and verified a second pod read the report and could reach scouts while external HTTPS timed out. Actual verdict shift remains unmeasured. The owner approved cautious profile-grounded feasibility/learning inference; scoring@v4 and hosted provenance are versioned, with one separate development check and original held-out results preserved. The new 300-row training candidate packet is AI-authored and entirely unlabelled, not human review or completed training.

2026-12-04: Aoun and Nofal: assembled 300 validated Gemini draft labels from the original candidate packet, retaining accepted v4 labels and tracing missing-row v5 replacements separately. Charged attempts total 300 including failures and one diagnostic; billing is unverified. No human labels entered provider requests or training targets. Exported 180/20 role conversations on disjoint training/validation ideas; separate human-held-out inputs remain reserved. Score-level coverage gaps remain explicit and training/release readiness is false.
