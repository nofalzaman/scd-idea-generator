# Hosted scoring through M5

Gemini is called only by M5 at its fixed Google endpoint. The configured model is gemini-3.5-flash-lite. M10 uses the authenticated internal /score-hosted route after local validation fails when GEMINI_FALLBACK_ENABLED=true. Each provider has at most two scoring attempts. A rate-limit response ends that provider attempt sequence. Schema, dimension, citation and exact-excerpt checks use the same implementation for both providers.

GEMINI_API_KEY is read from the optional gemini-credentials Kubernetes Secret in the tools pod. Local configuration stays in ignored .env. The example template contains a blank placeholder. Source collection uses its existing configuration.

M3 reserves the larger model allowance only when hosted fallback is configured. Excessive automatic allowance pauses for approval. The validator and orchestrator timeouts cover bounded local and hosted calls. Reported usage includes both providers and Gemini thinking output tokens where supplied. Fallback results retain their Gemini model name and attempt histories. They bypass the local-model score cache. Provider account billing must be checked before reporting a monetary cost for hosted evaluation.

The live test used an artificial connectivity idea and a public API-catalogue excerpt. M5 returned validated Gemini output. A separate controlled local-failure fixture inside the scorer exercised the real hosted request and returned fallback=used. This proves deployment and fallback routing. Model accuracy still requires held-out evaluation. An automatic approval review rejected exporting held-out evaluation inputs during this task, so those inputs were excluded from the diagnostic. Explicit authorization is required before sending that packet.

The current hosted route covers dimension scoring. Discover/critic agent fallback and the full three-model evaluation remain separate work. Training examples and model comparisons must preserve the reviewed held-out reservation.
