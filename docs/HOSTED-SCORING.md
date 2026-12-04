# Hosted scoring through M5

Gemini is called only by M5 at its fixed Google endpoint. The configured model is gemini-3.5-flash-lite. M10 uses the authenticated internal /score-hosted route after local validation fails when GEMINI_FALLBACK_ENABLED=true. Each provider has at most two scoring attempts. A rate-limit response ends that provider attempt sequence. Schema, dimension, citation and exact-excerpt checks use the same implementation for both providers.

GEMINI_API_KEY is read from the optional gemini-credentials Kubernetes Secret in the tools pod. Local configuration stays in ignored .env. The example template contains a blank placeholder. Source collection uses its existing configuration.

M3 reserves the larger model allowance only when hosted fallback is configured. Excessive automatic allowance pauses for approval. The validator and orchestrator timeouts cover bounded local and hosted calls. Reported usage includes both providers and Gemini thinking output tokens where supplied. Fallback results retain their Gemini model name and attempt histories. They bypass the local-model score cache. Provider account billing must be checked before reporting a monetary cost for hosted evaluation.

The live test used an artificial connectivity idea and a public API-catalogue excerpt. M5 returned validated Gemini output. A separate controlled local-failure fixture inside the scorer exercised the real hosted request and returned fallback=used. This proves deployment and fallback routing. Model accuracy still requires held-out evaluation. An automatic approval review rejected exporting held-out evaluation inputs during this task, so those inputs were excluded from the diagnostic. The project owner subsequently explicitly authorized sending the 60 reviewed idea/profile/public-evidence inputs to Gemini. Human score labels remain local. The resumable benchmark records incomplete results honestly when interrupted; its completion status is separate from these connectivity checks.

The current hosted route covers dimension scoring. Discover/critic agent fallback remains separate work. The actual post-calibration three-model evaluation is recorded in docs/LOCAL-FINETUNING.md. Training examples and model comparisons must preserve the reviewed held-out reservation.

Run the hosted benchmark with `python -m jobs.hosted_scoring_benchmark --out outputs/gemini-human-benchmark-v1 --pause 15`, with the internal SERVICE_TOKEN supplied privately and the M5 service forwarded to localhost:18805. The saved input hash and model must match when resuming. Completed role responses are reused, paired dimensions share a role response, and provider failures stop the run. Raw responses remain under ignored outputs. Unknown billing is represented as null in evaluation reports.

## Prompt scoring@v4: approved profile-grounded inference

On 2026-12-03 the owner allowed cautious feasibility and learning scores from relevant tool excerpts combined with the saved profile and effort estimate. The prompt distinguishes inference from observed facts, asks for confidence at most 0.7 for indirect tool support, and still requires exact supplied excerpts. Unrelated tools and hours alone do not justify scores. Other dimensions retain their evidence requirements. This clarifies inference without changing the anchor scale.

M5 exposes authenticated /score-hosted/metadata and attaches hosted identity to each score. Benchmark resume requires matching input, model, prompt, rubric and implementation identities. Use a new output directory after a change. Historical v3 results remain unchanged. Because clarification followed inspection of held-out results, a rerun is a post-calibration comparison, not an untouched test.

The deployed v4 development check uses a new AI-authored chart smoke-test gallery idea and a real Dash excerpt. After an initial provider-error result, one retry returned feasibility 4 and learning 4, each with 0.6 confidence and validated source support. This demonstrates that the implementation can make the approved inference; it is not evidence of accuracy against human labels. The evidence records both the earlier error categories and the successful response.

## Prompt scoring@v5: bounded format repair

The training run exposed numeric zero outputs without source support and malformed responses. Version v5 explicitly distinguishes numeric zero from abstention, keeps reasons and verbatim excerpts bounded, and uses a fixed server validation category for the single repair attempt. It never re-inserts the invalid model response as instructions. Both local and Gemini transports receive the repair turn, and traces preserve each actual attempt prompt. Numeric citation validation is unchanged. Previously accepted v4 training labels remain frozen; any v5 replacements are limited to missing rows with separate provenance and a combined provider-attempt ledger.

Gemini generation now receives the same JSON Schema via responseJsonSchema, including confidence and score bounds, in addition to the JSON MIME type. Local post-validation remains mandatory: structured generation does not establish source support or semantic correctness. The implementation identity changes, so an additional missing-row retry uses a separate journal and shares the original attempt budget.

## Prompt scoring@v6 and completed comparison

The current prompt keeps the same source text as Unicode rather than expanding multilingual excerpts into ASCII escapes. New benchmark identities prevent mixing cached v5/v6 results. The fresh v6 comparison completed all 60 rows through M5 (40 role responses), after resuming a local port-forward failure through a tools-only Kubernetes service proxy. Final structure/citation checks passed, but numeric human-label coverage remained zero; correct abstention was 41/47. Historical pre-calibration results and unchanged human labels remain intact.

## Cost observation coverage

A scoring reply retains the legacy numeric cost carrier for compatibility, but it is not a bill measurement unless cost_measured is explicitly true. Missing provider pricing, failures and Gemini draft/evaluation calls remain unmeasured. M9 returns a null aggregate when any role is unmeasured; workflow events and M13 traces preserve that absence. Only a no-call score-cache reuse marks the additional model charge as a measured zero. This does not estimate electricity, hardware or total operating cost. Gemini attempt traces carry their actual provider instead of being labelled Ollama. Prompts, scoring rules and reserved human labels are unchanged.
