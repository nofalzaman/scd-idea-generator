# Shared API and ownership

Contracts are defined once in `shared/contracts.py`. Generate standalone JSON Schemas with
`python -m shared.export_schemas`; CI uses `--check` to detect drift.

Only M1 is a public application API. UI traffic uses `/api` through its reverse proxy; internal service
addresses are runtime settings. Login/session handling must not expose model or source credentials to the browser.

| Public interface | Owner | Capability |
|---|---|---|
| POST /auth/register, /auth/login | Aoun, M1/M2 | Account and authenticated session |
| GET/PUT /profile | Aoun, M2 | Persist profile and increment profile version |
| POST /discover, /validate | Nofal, M3 behind M1 | Snapshot profile, create run, return run ID |
| GET /runs/{id}, /runs/{id}/events | Aoun gateway / Nofal events | Owned run and resumable SSE progress |
| POST /runs/{id}/answer, /runs/{id}/approve | Nofal, M3 | Resume only the relevant pending clarification/approval |
| POST /ideas/{id}/challenge, /ideas/{id}/whatif | Nofal workflows / Aoun history | Recheck claims and create a freshly evaluated version |
| GET /ideas, /ideas/{id}/versions, /compare | Aoun | Owned history and six-dimension comparison |
| GET /metrics | Aoun, M13 | Agent latency/cost, cache, fallback, approvals, blocked injections |

Internal endpoints: M5 `/fetch`; M6 `/search`; M10 `/score`; M11 `/verdict` and `/whatif`;
M12 `/check`; M13 `/trace` and `/runs/{id}/trace`. All services expose `/health` and `/ready`.
Process liveness and dependency readiness must be distinct checks.

## Evidence and scoring

Four scorer agents cover six dimensions: demand/pain; competition/differentiation; feasibility/learning; risk.
Each dimension has its own rubric and validated DimensionScore even when produced by the same agent.
Unsupported output uses `score=null`, confidence zero and a reason. A fabricated evidence ID is invalid.
M11 decides the verdict; no scorer response contains a verdict field.

Independent source identity is separate from platform, card and chunk identity. Multiple chunks from a card
are not additional sources. Cross-platform copies must be reconciled in ingestion before counting independence.

## Live events and caching

RunEvent carries a monotonic, per-run sequence for SSE IDs and reconnect handling. States and approval/answer
decisions must be persisted before progressing. A run belongs to the authenticated user, not a user ID supplied
by the browser. Budget events include actual costs; unknown provider costs must be marked unknown in metadata.

Cache identity includes normalized idea, profile content/version, engine/config/rubric/model versions and KB
snapshot version. Cached hits are explicit events and cannot reuse an approval from a different run.

## Current implementation status

Contracts, M2 migrations/repositories/account/profile/run/history persistence and the M1 authenticated gateway
are implemented and tested natively. Internal endpoints require a service secret. Browser session cookies are
HTTP-only; mutation origins are checked; credentials are omitted from validation errors. Redis provides shared
production rate limits, with an explicit native-only in-memory test path. Events have atomic sequence IDs and
SSE reconnect support. Run state transitions use compare-and-set; original profile snapshots are immutable.

The gateway delegates Validate/Discover to M3; the actual agent workflows, UI and cluster deployment are separate
workstreams. Recorded workflow tests are labelled fixtures. No real model or retrieval quality is claimed here.

Phase 3 intake adds optional target_customer and estimated_hours to IdeaInput. These are student declarations, not discovered market facts. Missing values can trigger a persisted clarification when the evidence gate is otherwise satisfied. Six initial AI-assisted score rubrics are versioned under rubrics/; they do not represent human-calibrated or fine-tuned scoring.
