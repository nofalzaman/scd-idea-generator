# M13 trace and replay foundation

M13 is deployed with owner-authenticated gateway trace/metrics routes, persistent storage, workflow/model-attempt instrumentation and a dashboard. Existing run-event screenshots alone are not full M13 traces. Actual recorded-call replay and source-drift evidence are retained separately. Paired human-verdict drift and comprehensive workflow replay remain incomplete.

M13 has internal authenticated POST /trace, GET /runs/{id}/trace and GET /metrics?user_id=... routes. Every trace read/write verifies the run owner against M2. Metrics verify the profile and restrict rows to the supplied owner; M1 must derive this identity from the authenticated session before exposing it. Direct browser access to this internal API is not an intended user flow.

Trace records preserve measured tokens/cost/latency, model/prompt/rubric versions, input/output, retry/cache/fallback/approval/injection observations and an aware timestamp. Missing measurements remain null. Each owner/run/step key is immutable: identical delivery retries reuse the first timestamp; changed observations conflict. Parents must have a lower step ID. Pagination exposes next_after and never implies the first page is the entire run.

The independent agentops_trace_v1 SQL table is created by M13 without changing the M2 Alembic schema. Production requires PostgreSQL via DATABASE_URL. Native fixtures use file-backed SQLite. No live database migration or trace collection was performed for this PR. Future trace-schema changes require explicit versioned migration; do not drop/recreate stored traces.

Structured credential keys (including nested authorization, cookies, passwords and service/API tokens) are redacted before persistence. Redacted records cannot be replayed. Collectors must not capture authentication endpoints/headers, secrets in URLs, or raw provider error strings. This redactor is not a guarantee that arbitrary free text contains no secret. Raw traces may contain private student/source text; keep them private unless reviewed for publication. Size is bounded at 64 KiB per step and 10,000 possible step IDs per run. Do not silently truncate a model input and then claim an exact replay.

Metrics report observation coverage, not just averages: missing costs do not become free calls, unknown latencies do not become zero, and absent cache lookup observations do not become misses. Latency is per-agent nearest-rank p95. Only tool/model call records contribute cost totals; collectors must not charge the same call in both a parent and a child. The current metrics endpoint reads at most 10,000 owner-scoped rows and explicitly marks truncation. It is not yet a production dashboard or load benchmark.

## Offline replay

RecordedService implements the normal service-call interface using a single owner/run bundle. It matches tool, method, path, body and params exactly, advances each call once, reproduces recorded errors, refuses unknown calls and rejects unused records. It constructs no HTTP/model client and has no live fallback. Parallel captures must use stable per-tool call ordering before this replay can reproduce them.

`python -m services.agentops.replay --trace outputs/trace.jsonl --calls outputs/calls.json --tool kb --out outputs/replay.json`

Each calls.json entry has method, path, body and params. Record input has the same four keys. Trace JSONL uses TraceRecord. The CLI replays recorded service calls, not an entire agent run or model computation; full orchestrator replay is still pending. Synthetic tests cover invalid scorer JSON, timeout, empty-source and poisoned-text recordings; an actual live trace/replay demonstration is still required. No human scoring labels are needed for this work.


## Validate supervisor replay

`python -m jobs.replay_validate --bundle outputs/private-replay-bundle.json --out outputs/private-replay-result.json` executes the actual Validate supervisor against recorded KB, validator and verdict responses and a strictly scoped in-memory state/event store. It constructs no network/model client and disables Redis. It verifies ownership, unique step IDs, redaction, exact dependency requests, complete consumption and expected status/result/error. A mismatched request cannot be accepted merely because the workflow catches it and enters FAILED. The CLI requires the captured source commit and clean implementation files.

The JSON bundle contains `source_commit`, the fresh QUEUED `initial` RunSnapshot, `records` as TraceRecord objects, `expected` with explicit status/result/error, and the recorded `token_budget`/`hard_token_limit`. Keep it under ignored outputs: profiles, source excerpts and model replies are private data. Never put cookies, tokens or provider headers in the bundle. The output includes the replayed result and must also remain private unless reviewed for publication. Choose a new output filename; previous results are not overwritten.

This covers uncached Validate execution, including bounded recorded clarification and approval continuations when their actions are supplied. Recorded dependencies (including M11) are substituted, so matching a verdict does not revalidate scorer semantics or independently rerun the verdict engine. Cached traces, Discover and what-if/challenge entry points remain excluded. Five fixture tests exercise success, timeout, empty source, malformed scorer output, mismatched/redacted data and owner/continuation rejection; live clients are blocked during replay. These are reproducibility tests, not new live model acceptance evidence.


## Recorded decisions and exact trace text

A replay bundle may include `actions`: a list of one initial execution and at most seven decision continuations. Each action contains timezone-aware `at` and a `response`; the first response is null. Later responses use the normal clarification or approval schema, matching the saved waiting state. Times must be nondecreasing and cannot precede run creation. The offline supervisor uses those recorded times for its 15-minute decision deadline, so expiry can be reproduced without changing the computer clock. Extra actions after a terminal state and incomplete paused runs fail validation. No live approval or model request is sent.

Capture the actual execution times and responses; do not change a time to force approval or avoid expiry. Tests replay approval, decline, clarification and expiry with live clients blocked. Earlier single-execution bundles remain supported when source identity matches.

TraceRecord now preserves leading/trailing whitespace and newlines inside requests, prompts and responses. The inherited form-field normalizer had stripped these bytes, which caused an exact clarification replay to fail on the initial query's trailing space. A nested JSON round-trip test guards the fix. Older stored rows may already have lost whitespace; they are not rewritten and must not be advertised as byte-exact captures. Fresh captures are required where that loss prevents strict request matching.
