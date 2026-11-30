# Public source collection

All scout requests go through the authenticated M5 `/fetch` endpoint. Callers select typed operations rather than URLs. Only HTTPS destinations for the official GitHub API, official HN Firebase API and public YC company pages are possible. Source text always remains untrusted.

- GitHub API: https://docs.github.com/en/rest/search/search . Public, original, non-archived repositories only. Anonymous budgets are conservatively capped at six requests/minute and fifty/hour.
- Hacker News API: https://github.com/HackerNews/API . Show HN stories only; deleted/dead entries are excluded. Product links are identities, never automatically followed.
- YC: https://www.ycombinator.com/robots.txt . Only public company pages; filtered `/companies?*` URLs are prohibited. The JS directory is not scraped through private/internal APIs. A checked-in public slug seed list provides bounded collection. Founder biographies are excluded.

M5 respects wildcard/end-anchor robots rules and longest-match precedence. The HN robots policy explicitly permits `.json` API paths. It fails closed when robots cannot be verified, refuses redirects/private DNS addresses, bounds response size, caches results and limits retries. SQLite cache/rate counters reside on a dedicated PVC shared by M5 workers. M4 is deployed as one replica with Recreate semantics and persistent job state; interrupted jobs are marked honestly and collection can resume using the existing snapshot/cache.

The native collection produced 2,963 source records from three platforms. `data/snapshots/public-cards.manifest.json` records exact counts, SHA-256, timestamp and two YC fetch failures. Final deduplicated index counts are reported separately by M6. GitHub dominates this sample; it is not a representative market survey. Missing problem/customer labels remain unknown rather than generated facts. Project listings alone do not prove demand, willingness to pay or feasibility.

## Running collection

Set SERVICE_TOKEN privately, start M5 with `uvicorn services.tools.api:create_app --factory`, then run `python -m services.scouts.collect --tool-url http://127.0.0.1:8000`. Do not put tokens on the command line or commit runtime caches. M4 also exposes authenticated POST `/collect` and GET `/jobs/{id}`. The daily Kubernetes CronJob triggers M4; its log contains a job ID, not proof that collection has finished. Check the resulting M4 job state and manifest.

NetworkPolicy permits only M5 to reach public IPv4 HTTPS. M4 can reach M5 but cannot fetch public pages directly. Kubernetes enforcement evidence must be measured after deployment; the manifest alone is not proof.

## Observed Kubernetes verification

Committed images `79387d30cd3a39b779c14e2d993cca40c33cf97b` ran the scheduled trigger and its actual M4 job to SUCCEEDED. The refreshed cluster corpus contains 2,966 records (three newer HN stories than the committed native snapshot), with the same two unavailable YC pages recorded. An actual HTTPS request returned HTTP 200 from M5; the same request from the gateway timed out under the enforcing policy. See `docs/evidence/sources/`. The gateway remains fixture-backed until Phase 3; this evidence does not claim real model-driven student verdicts.

The v2 sanitizer removes recognized model-directed command sentences and role wrappers from both fresh and cached payloads. It preserves factual/descriptive text and records warnings. It is a heuristic, so downstream context isolation/critic checks remain mandatory. A platform failure is recorded without suppressing requests to the other platforms.
