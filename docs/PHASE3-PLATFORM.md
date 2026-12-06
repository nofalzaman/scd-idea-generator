# Phase 3 scoring platform

M9 validators and the M10 scorer each have an image, internal service and constrained pod. Four validators call the scorer; only the scorer can reach the laptop Ollama endpoint. Public internet egress remains confined to M5. The private model connection is not an internet source connector.

This laptop profile resolves host.minikube.internal to 192.168.65.254 (verified with minikube SSH). The scorer policy permits only that /32 address on TCP 11434, plus existing cluster DNS. A different host mapping requires changing that narrow destination and checking it again; do not broaden the policy. The laptop must have the existing llama3.2:3b base model available. No model weights or credentials are committed. Model inference uses laptop resources outside the pod; pod resource samples do not measure total model GPU/RAM usage.

Kubernetes runtime settings select real workflows. The reviewed UI labels them experimental and shows true source evidence/abstentions. This is not a fine-tuned/calibrated release. Runtime readiness requires the real KB and registered model; missing dependencies cannot silently substitute fixtures. The initial empty KB must be ingested through kb-ingest first, as documented for Phase 2.

Compose now supports the same scorer/validators modules and defaults to real workflows. For an older existing .env that says fixture, set WORKFLOW_MODE=real explicitly for Compose; do not regenerate or replace retained-volume credentials. To reproduce historical Phase 1 fixture checks, explicitly select WORKFLOW_MODE=fixture. Local secrets initialization preserves existing files. The old phase1_smoke command is only for that deliberate fixture mode.

Pods use non-root users, read-only filesystems, dropped capabilities, bounded memory/CPU and internal authentication. Initial scorer/validators requests are 128Mi each, limits 384Mi each; these remain provisional until measured. The scorer limits concurrent requests to four and each attempt to ninety seconds, at most two attempts. A missing hosted provider is surfaced as fallback unavailable.

Actual deployment, private-host connectivity, failure/success handling and real gateway/UI-proxy results will be captured under docs/evidence/phase3. Do not infer execution from these manifests. Discover/critic, versioned caching and full U1-U10 release acceptance remain separate work.

## Actual deployment — 1 December 2026

Built and loaded all twelve module images at runtime source SHA `dc1dfe7a419b27507a761e11a5e7c20ba79ea353`. All thirteen long-running application/data pods became ready. M10 reached the private laptop model over HTTP 200 and recorded its full digest; public HTTPS from M10 and private-model access from the gateway timed out. M5 public HTTPS still returned 200.

The public API through the UI proxy actually performed two independent diagnostic runs: clarification -> approval request -> DECLINED without spending; and clarification -> approval -> SUCCEEDED with an INSUFFICIENT_EVIDENCE verdict from the real base-model path. Diagnostic ideas were AI-authored and are not held-out evaluation. For these tests only, the automatic token allowance was intentionally set to one; it was restored to 80,000 and the orchestrator rollout verified afterward. Evidence is in deployed-real-validate.json, restored-budget.json and the network/pod/resource files. Resource output is a single post-run sample, not a peak/load benchmark. Earlier failed Phase 2 catch-up Jobs remain visible and are explained in that phase's evidence.

The local UI is available at http://127.0.0.1:18092 with a live-evidence preview banner. Manual browser screenshots are still required: (1) the preview/profile/idea intake, (2) a real clarification prompt, (3) an approval request before making a choice, and (4) the resulting cited verdict/missing-evidence list and activity. Keep the experimental banner visible. The diagnostic output can be screenshotted separately but does not replace browser screenshots. Use the workflow automation/n8n/Activepieces/Zapier example for this path; it is a diagnostic, not a recommended business idea. Approval prompts depend on the configured allowance; do not claim one if it did not appear.

Reproduce the diagnostic from the repo root with `python -m scripts.phase3_app_smoke --out OUTPUT_JSON` after deliberately setting the supervisor automatic allowance to one. Always remove that temporary deployment env override afterward and wait for rollout; normal settings come from the ConfigMap. The script creates an artificial account and credentials only in memory; no credential enters its report. Full Discover, critic, cache/version scenarios and calibrated/tuned-model release acceptance remain pending.

## Browser idempotency correction

A later browser-header diagnostic reproduced HTTP 502: PostgreSQL rejected the old 68-character deterministic run ID for varchar(60). SQLite had not enforced the length and the original cluster smoke had omitted Idempotency-Key. The application fix bounds new IDs, preserves full session hashes and reuses legacy native IDs. The store-only image was rebuilt from the committed fix and rolled out by Nofal; other module images remain at the previously recorded platform SHA.

The new public UI-proxy smoke records 202 on first/repeated requests, the same 60-character run ID, 409 for changed input under the same key and one idea version. Its deliberately excessive effort estimate reaches a real deterministic NO-GO without requiring model scoring. This is request-integrity evidence, not model-quality evaluation. All account credentials remain only in memory. The general Phase 3 smoke now sends the browser header too, and the targeted diagnostic is reproducible with `python -m scripts.phase3_idempotency_smoke --out OUTPUT_JSON`.

## Discover deployment — 1 December 2026

Aoun's Discover interface is connected to the saved parent/child workflow. Nofal built and loaded gateway, store, UI, scorer, critic, ideation and orchestrator images from source SHA `5519ef93bb4458f305595ba94b4f030fac6d74e3`; unchanged modules retain their previously recorded tags. Fifteen long-running application/data pods are ready. Image identities and a post-run resource sample are recorded under docs/evidence/phase3/discover-*. This is not a peak/load benchmark.

Before schema 002, a 12,058,708-byte PostgreSQL custom dump was saved privately under ignored outputs. The command completed and its format header was checked; a restore was not tested. No dump or credentials are committed. The compatible gateway was rolled out before the store migration. A checkpoint actually returned HTTP 200 with Discover disabled against the older supervisor; schema advanced 001 -> 002. Old schema-001 images are not a verified rollback target after this migration.

With a deliberately temporary one-token automatic allowance, the actual UI-proxy diagnostic exercised approval decline (DECLINED) and approval acceptance (SUCCEEDED), request-key retries, changed-input rejection and owner-scoped history links. The completed search returned no verified candidates because the gap analyst could not verify premises. This is an honest missing-evidence outcome, not evidence of useful recommendations or model accuracy. The normal allowance was restored to 80,000 in a finally block and verified in the ready supervisor.

Both new modules reached the internal scorer. Direct public TCP 443 and private Ollama TCP 11434 attempts failed; HTTP checks are retained too. Only M10 has the existing private-model route, and public source access remains through M5. Source collection, API keys and retained-volume secrets were not regenerated.

Manual browser evidence: open http://127.0.0.1:18092, log in (or register) and save your profile; refresh the page to obtain current readiness, then select Discover. Capture (1) the niche/general intake and profile context, (2) live activity and any actual clarification/approval prompt, (3) the final shortlist or honest missing-evidence state, and (4) reopening the search from Your history. Keep the experimental banner visible. Do not label an empty search as a ranked success. Approval is allowance-dependent; the diagnostic JSON records the deliberately lowered test allowance, which is no longer active. Automatic API evidence does not replace these manual UI screenshots.

Discover's live path is deployed, but full U1–U10 acceptance is still pending: challenge/what-if/version comparison, version-aware caching and calibrated model quality remain separate work. No fine-tuned model or independent human sign-off is claimed.


## Versions, challenges and cache deployment — 1 December 2026

The four supplied Discover browser screenshots are preserved unedited under `docs/evidence/phase3/ui/`, with captions distinguishing an empty result from a verified recommendation. The updated interface also corrects the older Discover breadcrumb.

Nine modules (gateway, store, verdict, scorer, validators, critic, KB, orchestrator and UI) were built and loaded from committed source `b8a15ba697553ab7a895fce3d72064f96979cae4`. The remaining modules retain their recorded earlier image identities. All thirteen application deployments and both data pods became ready. The compatible gateway preceded the additive store migration 002 -> 003. A private 12,061,282-byte PostgreSQL dump was created before migration and its header checked; restore was not tested. No backup or credentials are committed. Schema-002 application images are not a verified rollback target after this migration.

Docker stopped responding while the host drive was nearly full. Only explicitly retired SCD image export files were removed; retained data, models and current-image exports were preserved. A normal Docker Desktop restart and restart of the existing minikube profile recovered the platform. No cluster reset, volume deletion or credential regeneration was performed. Historical failed ingestion Jobs remain visible and are not presented as passing release evidence.

The actual UI-proxy diagnostic in `deployed-revisions.json` verified real Redis retrieval/verdict hits, a concrete effort edit creating version 2, idempotent retry, an unsupported objection creating version 3 without a score penalty, unchanged original results, version history and six-dimension comparison. Version 2 returned INSUFFICIENT_EVIDENCE. The objection was unverified because its dimension had no supported numeric claim; this does not demonstrate semantic critic accuracy. Valid-score cache reuse and accepted-objection adjustments are covered by fixtures, not claimed as live model-quality evidence. AI-authored diagnostic accounts are separate from evaluation data.

The normal automatic allowance remains 80,000, real workflow mode is enabled and Redis is configured. M3 has only the added internal Redis and critic routes. Cache keys bind the profile, evidence snapshot, model, prompts, rubric and engine identities; what-if revisions call the deterministic engine again. Browser clients cannot submit scores. Saved scored evaluations and earlier versions are immutable and owner-scoped.

Manual screenshots still needed for the new interface: open http://127.0.0.1:18092 and refresh; (1) open a completed result, edit a concrete customer/effort field under what-if and show version 2; (2) submit a citation-backed objection and capture its actual outcome; (3) open history and capture two completed versions in the six-dimension comparison; (4) if displayed, capture an actual cache-hit activity event. Keep the experimental banner and honest missing-score labels. Do not claim an accepted challenge or positive verdict unless it actually occurs. The artificial diagnostic credentials are intentionally not saved; use your own account.

Hosted Linux CI passed 204 Python tests and 15 UI tests at the runtime source commit, plus all required image scans, retrieval and manifest checks. A separate clean targeted review run passed 17 challenge/cache/model-identity tests. Fine-tuning, independent human labels, calibrated quality, full U1-U10 acceptance, AgenticOps and Jenkins release verification remain pending.


## Exact browser capture steps — 2 December 2026

Challenge outcome:
1. Open http://127.0.0.1:18092, refresh, log in and open PR Ready's completed version from Your history (Open versions, then the completed version).
2. Scroll to Explore a change. Keep the original. Below the new-version button, expand the small Challenge a scored claim disclosure.
3. Select Demand & pain. Enter an objection such as: The cited product descriptions do not establish recurring demand from student teams. This is a diagnostic objection, not independent evaluation data.
4. Read and tick a relevant saved source under Supporting saved sources. Without a tick the Ask the critic button is disabled. If no saved scoring inputs exist, revalidate the old run first.
5. Click Ask the critic, respond to an approval request if one actually appears, and wait for completion.
6. Scroll back to the version-actions section. Capture the new version and the Challenge unverified/defended/accepted message and reason. Current abstained demand scores normally yield unverified because no supported numeric claim exists. Keep that honest result. The collapsed input alone is not an outcome screenshot.

Cache hit:
1. Open the normal Validate an idea form, not the what-if form. Use PR Ready's original fields. For a quick hard-gate diagnostic, set estimated effort to 1000 hours (greater than the current 240-hour capacity). This is a test input, not a revised realistic estimate.
2. Submit and wait for the first result. Copy every field exactly, including title, text, customer, niche and effort. Do not edit/save the profile or change the data/model.
3. Press F5. This resets the browser's request key; clicking the identical button again without refreshing intentionally reuses the existing run and does not test caching.
4. Re-enter the exact same fields in normal Validate and submit within five minutes. The 1000-hour hard gate can avoid model scoring; no positive verdict is implied.
5. Scroll to Run activity above the verdict. Capture a row literally saying retrieval cache hit or verdict cache hit, with the cache tag and completed status. A cache miss, faster response or reopening history is not a hit screenshot.
6. If only misses appear, verify inputs/profile are unchanged and repeat a new request promptly. Evidence/model changes, unavailable metadata/cache or expiry cause legitimate misses. Transient scorer failures are deliberately not cached as reusable verdicts, so the original 40-hour insufficient-evidence run may not produce a verdict hit.


## Bounded authenticated gateway measurement — 4 December 2026

`python -m scripts.gateway_load --base-url http://127.0.0.1:18112/api --out outputs/gateway-load-NEW.json` runs at most 100 profile reads with five concurrent requests through a loopback UI proxy. It creates one throwaway diagnostic account, saves a profile and logs out; credentials/cookies and response bodies are excluded from the report. It makes no model or hosted-provider call. Keep existing results and choose a new output filename.

Actual run: **100/100 valid HTTP 200 responses**, five concurrent requests, 1.995 seconds total, 50.14 requests/second, nearest-rank p50 **97.1 ms**, p95 **131.1 ms**, maximum **152.0 ms**. The timestamped report includes raw pod CPU/memory samples and gateway HPA state before and after. All 15 service deployments were ready before the run.

This short, shared-session read burst does not demonstrate full workflow throughput, inference capacity, distinct simultaneous students or HPA scale-out. Metrics-server samples can overlap during such a short run; resources remain provisional rather than being reduced from idle observations. Screenshot: show the saved measurement fields with the scope/limitations, then `kubectl --context scd-idea-generator -n idea-validator top pods` and `get hpa gateway`. Do not describe one replica at low CPU as a scale-out demonstration.


## Isolated model rollout failure and undo — 4 December 2026

An actual diagnostic changed only scorer-experiment from the tuned model to an intentionally missing model. Revision 2 had zero ready replicas and rollout status timed out after 30 seconds. `kubectl rollout undo deployment/scorer-experiment` created revision 3 and restored the original image/model with one ready replica. The student-facing scorer image/revision/readiness were identical before and after. Evidence: `docs/evidence/platform/scorer-rollback-20261204.json`.

This isolated deployment uses Recreate and briefly becomes unavailable during the diagnostic. It is not a zero-downtime claim or final main-release rollback. Do not run this on the student-facing scorer. Manual screenshot: show the saved evidence's before/failed/after model, revision and readiness fields, plus the timed-out rollout and successful undo commands. The actual original console is retained locally under ignored outputs.

Nofal also captured a native committed Validate supervisor execution against the cluster's real KB/store/verdict services, followed by exact offline terminal replay. The 1000-hour diagnostic made zero model calls and returned INSUFFICIENT_EVIDENCE, with the same result offline. Public proof excludes the private owner/profile/trace bundle and records only its hashes. See `docs/evidence/agentops/live-validate-replay.json`; replay implementation is in PR #111. This does not establish cached/Discover/multi-action replay or model quality.


## Bounded local inference and resources — 4 December 2026

`scripts/inference_probe.py` executes one native Validate supervisor with the real cluster KB/store/verdict and four parallel validator roles through scorer-experiment. It checks the experiment's identity and explicit disabled hosted fallback before reading the project token into memory. Inputs are AI-authored development data; passwords, session tokens, raw profiles and model text are excluded from reports. The command refuses dirty source, output overwrites and output outside ignored outputs.

Start project-only loopback tunnels: service/store 18121:8000, service/kb 18122:8000, service/verdict 18123:8000, and deployment/scorer-experiment 18124:8000, each with the explicit scd-idea-generator context, idea-validator namespace and --address 127.0.0.1. Run `python -m scripts.inference_probe --out outputs/NEW-local-inference.json`. No profile/approval or provider key is requested from a real student. The bounded native diagnostic allowance is 200,000 tokens, with no hosted fallback.

Two actual runs took **17.256 s** and **13.748 s**, each exercised all four roles and received valid final responses after bounded retries. Both returned **INSUFFICIENT_EVIDENCE**. This verifies execution, not scoring quality. Observed whole-device GPU samples reached **2,895 MiB** and **90% utilization** across the runs; these are sampled maxima, not proven peaks or isolated process attribution. The second saved spend event retained cost_usd=null, cost_measured=false and hosted_fallback_used=false.

Raw timestamped samples, roles, source/model identities and coverage are in docs/evidence/platform/local-inference*.json. Metrics-server windows overlap and can predate a short burst, so these samples do not justify claiming instantaneous CPU peaks or reducing resource requests. This is not gateway throughput, sustained capacity, multi-user load or full cluster-supervisor execution. Resource settings remain provisional for broader workloads.

## Deployed cost and trace corrections — 4 December 2026

Six changed modules (UI, AgenticOps, orchestrator, validators, scorer and tools) were built from commit `09185d00e4c5fa294896ee313a2499e000ce2200`, verified by image revision labels, loaded into the project minikube cluster and rolled out successfully. The default remains `llama3.2:3b`; the experimental tuned model was not promoted. Evidence is in `docs/evidence/platform/observability-*-20261204.json` and `observability-summary.json`. This changed-module development rollout is not final main-SHA release verification.

Actual API checks used disposable synthetic transport records without generating model responses. Empty-evidence scoring retained `cost_usd: null` and `cost_measured: false` with zero attempts. POST and persisted GET preserved nested spaces/newlines, an identical retry retained its timestamp, a whitespace-only mutation returned 409, a structured synthetic key was redacted, and a different owner received 404. The queued diagnostic was cancelled and its session logged out. These checks establish transport behavior rather than model quality.

The actual served production UI bundle includes the unmeasured-cost and measured-increment labels and excludes the historical false-zero spend label. UI components separately test partial measurement and cache semantics. Preview: http://127.0.0.1:18092/. No provider price or billed cost is inferred from a local call, absent price data, or a default numeric zero. Historical screenshot values of $0 remain historical and are not billing measurements.

## Actual cached native Validate capture and replay — 5 December 2026

Nofal ran the committed native supervisor against the real project-cluster store, KB and verdict services with a disposable diagnostic account and process-memory cache. The 1000-hour diagnostic intentionally exceeded 240 available hours, made zero model-generation/hosted calls and returned NO-GO. The cold run recorded four cache operations, zero hits, one KB call and one verdict call. The warm run recorded two retrieval/verdict hits and zero KB, validator or verdict calls. Both bundles exactly matched expected outcomes offline with HTTP/socket/Redis constructors blocked and then passed the source-checked replay CLI. Session logout completed. Public proof contains hashes and counts only: `docs/evidence/agentops/live-cached-validate-replay.json`.

This is a native cached workflow diagnostic, not gateway throughput, production Redis expiry, a scoring-quality pass or final release. Scoring-cache transport paths are separately covered by fixtures; no live scoring-cache acceptance is inferred.

To reproduce from the captured implementation commit, first open four project-only loopback tunnels, each in its own terminal:

```powershell
kubectl --context scd-idea-generator -n idea-validator port-forward service/store 18221:8000 --address 127.0.0.1
kubectl --context scd-idea-generator -n idea-validator port-forward service/kb 18222:8000 --address 127.0.0.1
kubectl --context scd-idea-generator -n idea-validator port-forward service/verdict 18223:8000 --address 127.0.0.1
kubectl --context scd-idea-generator -n idea-validator port-forward service/validators 18224:8000 --address 127.0.0.1
```

Run `python -m scripts.cache_replay_probe --out outputs/cache-NEW` from the project root with clean implementation files. The command refuses an existing output directory or a destination outside ignored outputs, checks the expected service modules, reads only the project service token in memory, creates a synthetic account/profile and logs out. Private bundles contain profile/source data; do not commit them. Run `python -m jobs.replay_validate --bundle outputs/cache-NEW/cold-bundle.json --out outputs/cache-NEW/cold-cli.json`, and similarly for warm. Keep the exact captured source commit checked out. Original observations are never overwritten. Close only these four diagnostic tunnels afterward; keep the UI preview connection.

## Actual native Discover decline replay — 5 December 2026

Nofal ran the committed Discover supervisor against the real project-cluster store and KB with a one-token diagnostic allowance. Ideation, scorer and verdict clients were explicitly blocked. It retrieved one real source snapshot, paused for approval, then processed a synthetic diagnostic decline. The parent reached DECLINED without creating children or making a proposal/model/hosted call. Two recorded actions reproduced the terminal outcome offline with live clients blocked and then passed the exact-source replay CLI. Session logout completed. Public proof: `docs/evidence/agentops/live-discover-decline-replay.json`; raw profile/source bundles remain private.

This establishes the native parent-decline path, not useful Discover recommendations, live child-model acceptance, a human approval decision or production scheduling. Parent/child graph, ranking, clarification and child-decline replay are separately tested with explicitly labelled transport fixtures.

Reproduce from the captured implementation commit: forward project store and KB to loopback ports 18321 and 18322, respectively, using `kubectl --context scd-idea-generator -n idea-validator port-forward service/store 18321:8000 --address 127.0.0.1` and the equivalent `service/kb 18322:8000`. Then run `python -m scripts.discover_replay_probe --out outputs/discover-NEW` from the clean project root. The command refuses unsafe/existing output destinations before service/secret access. It checks service identity and keeps credentials in memory. Run `python -m jobs.replay_discover --bundle outputs/discover-NEW/bundle.json --out outputs/discover-NEW/cli-result.json` while the exact captured commit remains checked out. Do not overwrite earlier observations or publish raw bundles; close only these two diagnostic tunnels afterward.


## Actual unverified challenge replay — 5 December 2026

The fixed local store/KB/verdict diagnostic completed an explicitly synthetic 1,000-hour idea through the actual capacity gate, then saved a version-2 unverified challenge with no numeric claim to reduce. Original run and scores stayed unchanged. The fresh revision used one verdict request and no critic/model/hosted call; offline replay with HTTP/socket/Redis blocked and the exact-source CLI both matched. Sanitized source/hash proof is in docs/evidence/agentops/live-unverified-challenge-replay.json; full inputs/replies remain private. This does not establish accepted-objection quality or a final release.

Reproduce with `python -m scripts.revision_replay_probe --out outputs/NEW`, with temporary loopback project service forwards store18421, kb18422 and verdict18423. It checks service identity before reading the in-memory project credential, permits no generation, logs out its diagnostic session and refuses existing/non-output paths. Close diagnostic forwards afterward.


## Actual what-if revision replay — 5 December 2026

The guarded diagnostic changed estimated effort from 1,000 to 900 person-hours on a fresh version 2, using the actual local store/KB/verdict. Both estimates exceed 240 available hours, so both actual outcomes remain NO-GO; no positive verdict is invented. The original run stayed unchanged. One KB and one verdict call occurred for the revision; no scorer, critic or hosted request occurred. Complete fresh replies and terminal scoring snapshots matched offline with HTTP/socket/Redis blocked and through the exact-source CLI. New abstention details differ after reevaluation; scores_unchanged=false is preserved in the summary rather than claimed as a challenge invariant. Private bundles remain ignored.

Reproduce using `python -m scripts.revision_replay_probe --action whatif --out outputs/NEW` with the same fixed loopback service forwards as the challenge diagnostic. Source/hash proof: docs/evidence/agentops/live-whatif-replay.json. This proves applied revision and reproducibility on a capacity-gated synthetic diagnostic, not market/model quality or accepted challenges. Diagnostic session logged out and temporary forwards were closed.


## Dashboard counter preview rollout — 5 December 2026

After reviewed PR152 passed all required checks, Nofal built the exact Aoun source UI865b534e84bcaeb09b9070b90eb58ac5272c7cbb, loaded the SHA-labelled image into the test cluster and rolled out only ui. It reached one updated/ready replica at observed generation11. The actual application bundle served through the restored localhost18092 preview contains all six counter labels and unmeasured semantics; /ready returned200. Image, asset hash and readiness proof are in docs/evidence/platform/dashboard-counters-rollout.json. The original preview forward expired with its old pod and was restored; no unrelated process was stopped. This is test-preview verification, not final main-SHA publication, personal browser acceptance or model quality.


## Actual decision observations — 5 December 2026

After joint PR155 passed all22 required checks, the full-SHA orchestrator and agentops images from70439e603d415dc90e81bf6603dcac4f4d96ed7d were loaded and rolled out on the local test cluster; both reached1/1 ready. A bounded native workflow diagnostic executed inside the deployed supervisor with real store/KB/AgenticOps services and model clients blocked. Its synthetic account recorded2 runs/7 observations/1 tool call, exactly1 approval request/1 decline/1 blocked input, zero approvals/fallbacks/model/hosted calls and unmeasured cost. The session was logged out. This is actual no-generation decision recording, not a human acceptance or live fallback success claim. Historical traces were not rewritten.

Use `python -m scripts.decision_metrics_probe --out outputs/NEW` from a clean exact implementation checkout. It validates fixed dependency hosts, ready deployed image identities and matching normalized workflow source hash. Credentials stay in the pod environment; raw private failure output is not published. Retained proof: docs/evidence/agentops/live-decision-observations.json and docs/evidence/platform/decision-metrics-rollout.json. Normal server budgets were not changed.

## Free-tier hosted admission rollout — 6 December 2026

Reviewed PR159 passed all22 checks and merged into dev at a7b69d60b359e3af4d2dafb8c3a578fabc2a2458. Nofal loaded the tools/scorer images from ba0ede924c5a2cae5f8217c7bea2b5fd8faa2420 and rolled out only those two deployments; each reached1/1 ready. The later fe7b5ea change only corrected the evaluation-image Docker context allowlist. Student-facing local model selection was unchanged.

The user explicitly confirmed free tier only. The mounted policy has zero input/output rates, $0 daily/idea money ceilings,20 M5 scoring requests per UTC day and8 per idea/profile, with at most2 provider attempts per reservation. It expires at2026-12-06T19:01:48Z (7 December00:01:48 Pakistan time), after which hosted admission fails closed until an operator renews a valid free-tier policy. Source manifests remain disabled by default; active configuration is ignored and mounted separately. No billing setting was changed or independently inspected.

The actual localhost M5 probe ran inside its pod using empty evidence. Admission returned a zero-dollar reservation and abstention with zero provider attempts and no call history. It consumed one conservative request reservation but made no Gemini generation call. Proof: docs/evidence/platform/free-tier-admission.json. This proves live policy loading/reservation, not provider availability, account billing verification, real billed cost or complete monetary approval UX. Existing source-cache/ledger data was retained. All422 Python tests, ruff and strict mypy passed; the packaged evaluation image matched both new baseline implementation hashes. Prior model quality shortcomings remain unchanged.

## Two-owner inference contention — 6 December 2026

A bounded native test created two distinct synthetic account/profile owners and released their Validate supervisors together against real store, KB, verdict and isolated scorer-experiment. Hosted fallback was explicitly disabled. Each owner was logged out. The first capture contains one owner's four immediate local-capacity429 rejections, while another owner's admitted feasibility response failed model validation. Both workflows safely returned INSUFFICIENT_EVIDENCE. Original capture: docs/evidence/platform/concurrent-inference-before.json.

M9 now retries only the exact local pre-generation capacity denial (429 plus its fixed local message), waiting2,4,8,16 seconds with at most5 admissions. It never retries provider quota, ambiguous timeout, other upstream errors or invalid generated responses. These waits add at most30 seconds; they do not add generation attempts to a rejected request or bypass model/provider limits. The validators implementation identity changes and therefore invalidates old scoring cache entries. Scorer prompts, model weights and student-facing model selection were unchanged.

One after-fix capture reached a final HTTP200 scorer response for all8 roles, after10 recorded capacity denials for the second owner. Native supervisor durations were15.099 and28.338 seconds. Feasibility still failed validation for both owners after bounded model repair; both_valid remains false, both results remain INSUFFICIENT_EVIDENCE. This is an admission handling improvement, not an overall model-quality/load pass. Capture: docs/evidence/platform/concurrent-inference-after.json. No success-only reruns were made.

Reproduce after committing source with fixed project loopback forwards: store18121, KB18122, verdict18123 and deployment/scorer-experiment18124. Run python -m scripts.concurrent_inference_probe --out outputs/NEW.json. The command refuses an existing result and requires the isolated tuned experimental model with hosted fallback false. Keep the actual failure exit code and resulting report. This is two short native workflows, not gateway throughput, sustained capacity, HPA scale-out, useful Discover acceptance or proof that resource requests can be reduced. GPU observations cover the whole device and Kubernetes metric windows may overlap. Production validators rollout is recorded separately after review.

The reviewed capacity fix PR162 passed all22 required checks and merged into dev at46c446d6f3b3aaad2714063c81122accffd4a254. Only the validators deployment was updated to scd/validators:25ff35865a06d9ed82faceb14df6d9736aae8952, reaching1/1 updated/ready at generation6. Pod-local normalized source hashing matched the exact checked-out validator implementation. Proof: docs/evidence/platform/contention-validator-rollout.json. No inference was invoked by this rollout identity check, and the student-facing model stayed unchanged.
