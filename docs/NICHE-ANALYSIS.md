# Niche analysis

M7 clusters normalized, mean-per-card M6 embeddings with deterministic K-means (seed 42, at most twelve clusters). Cluster names are derived from distinctive source keywords, not a model's unsupported market story. IDs are versioned by the KB snapshot; every cluster includes representative source card IDs and all assigned card IDs for inspection.

Monthly counts use source publication/creation dates. For GitHub this is repository creation, not product launch, revenue, demand or customer mentions. Unknown dates are counted explicitly. This GitHub-heavy sample is not a market census.

Computed features include platform diversity, snapshot share and structured customer/problem label coverage. Missing structured labels do not mean the raw text contains no customer clues. Coverage gaps identify missing evidence. Feature-combination hypotheses identify frequent tags found separately but not together in this sample; they include witness cards and are explicitly unverified. They must never be treated as proof of an unserved market or positive demand evidence.

The authenticated GET `/niches` endpoint caches by M6 snapshot. It refreshes when that snapshot changes and exposes cache hits. M7 can reach M6 internally; it does not fetch external pages or load another embedding model. Native real-snapshot evidence is in `docs/evidence/retrieval/niche-analysis.json`; the human retrieval baseline remains separate.

Trend rule `source-cohort@v1` compares the most recent three UTC months with the previous three, requires six records, and distinguishes rising (>=25% and three extra records), flat, declining and a saturated source-density proxy (>=10% corpus share without rising activity). Low observations return insufficient_evidence. These labels are source proxies, not verified market conditions. The API cache also keys on UTC month and algorithm version. M7 publishes complete versioned niche assignments back to M6 for actual named-niche filtering.
