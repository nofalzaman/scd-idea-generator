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

Each calls.json entry has method, path, body and params. Record input has the same four keys. Trace JSONL uses TraceRecord. The CLI replays recorded service calls, not an entire agent run or model computation; supervisor replay uses the separate bundle CLIs below. Synthetic tests cover invalid scorer JSON, timeout, empty-source and poisoned-text recordings; actual native captures are documented in the retained evidence summaries. No human scoring labels are needed for this work.


## Validate supervisor replay

`python -m jobs.replay_validate --bundle outputs/private-replay-bundle.json --out outputs/private-replay-result.json` executes the actual Validate supervisor against recorded KB, validator and verdict responses and a strictly scoped in-memory state/event store. It constructs no network/model client and disables Redis. It verifies ownership, unique step IDs, redaction, exact dependency requests, complete consumption and expected status/result/error. A mismatched request cannot be accepted merely because the workflow catches it and enters FAILED. The CLI requires the captured source commit and clean implementation files.

The JSON bundle contains `source_commit`, the fresh QUEUED `initial` RunSnapshot, `records` as TraceRecord objects, `expected` with explicit status/result/error, and the recorded `token_budget`/`hard_token_limit`. Keep it under ignored outputs: profiles, source excerpts and model replies are private data. Never put cookies, tokens or provider headers in the bundle. The output includes the replayed result and must also remain private unless reviewed for publication. Choose a new output filename; previous results are not overwritten.

This covers uncached Validate execution, including bounded recorded clarification and approval continuations when their actions are supplied. Recorded dependencies (including M11) are substituted, so matching a verdict does not revalidate scorer semantics or independently rerun the verdict engine. Recorded cache activity is supported when a complete cache recording accompanies the bundle; Discover graphs are supported separately below; what-if/challenge entry points remain excluded. Five fixture tests exercise success, timeout, empty source, malformed scorer output, mismatched/redacted data and owner/continuation rejection; live clients are blocked during replay. These are reproducibility tests, not new live model acceptance evidence.


## Recorded decisions and exact trace text

A replay bundle may include `actions`: a list of one initial execution and at most seven decision continuations. Each action contains timezone-aware `at` and a `response`; the first response is null. Later responses use the normal clarification or approval schema, matching the saved waiting state. Times must be nondecreasing and cannot precede run creation. The offline supervisor uses those recorded times for its 15-minute decision deadline, so expiry can be reproduced without changing the computer clock. Extra actions after a terminal state and incomplete paused runs fail validation. No live approval or model request is sent.

Capture the actual execution times and responses; do not change a time to force approval or avoid expiry. Tests replay approval, decline, clarification and expiry with live clients blocked. Earlier single-execution bundles remain supported when source identity matches.

TraceRecord now preserves leading/trailing whitespace and newlines inside requests, prompts and responses. The inherited form-field normalizer had stripped these bytes, which caused an exact clarification replay to fail on the initial query's trailing space. A nested JSON round-trip test guards the fix. Older stored rows may already have lost whitespace; they are not rewritten and must not be advertised as byte-exact captures. Fresh captures are required where that loss prevents strict request matching.


## Recorded Validate cache activity

A fresh bundle may include `cache_recording` with the exact `user_id` and `run_id`, an ordered `identities` list, and ordered `operations`. Each identity is the actual return from the normal cache identity function (including null on unavailable metadata). Each operation contains `method` (`get` or `put`), the exact hashed `key`, `value`, `ttl` for writes and a boolean `failed`. A get records its returned dictionary or null; a failed get has no value. Record attempted writes even when the cache fails. Never invent metadata or alter a key to force a hit.

Replay substitutes these observations, reexecutes normal cache-key construction and cache validity checks, and requires exact write values, TTL arguments, operation order and complete consumption. A sticky mismatch flag is checked outside the supervisor because normal cache errors are deliberately caught by the workflow. Recorded outages reproduce conservative misses without opening Redis. This does not reexecute Redis expiry or prove the original TTL elapsed correctly.

Recordings are limited to eight identity observations and one hundred operations; each identity/operation is at most 64 KiB and the entire CLI bundle stays under 10 MiB. Structured credentials and non-finite values are rejected. Nested text is preserved without form-field trimming. Raw recordings contain profile/source/model data and must remain private unless reviewed for publication. Free-text privacy review is still required.

Complete original service responses are necessary for exact cold-cache writes. Ordinary M13 validator parent records omit provider `call_history`; they may be insufficient even if child traces exist. Do not reconstruct or fill missing fields merely to make replay pass. A fresh private recorder must retain the actual original result within the size/privacy limits, or that run cannot establish exact cached replay. Existing incomplete recordings correctly fail.

Fixture tests cover warm, cold and failed cache paths, blocked HTTP/socket/Redis construction, changed keys/values/TTL/identity, extra/missing operations, owner mismatch, text preservation and credential/non-finite rejection. These are protocol and reproducibility tests, not model quality or live cache acceptance evidence.


## Discover parent and child replay

`python -m jobs.replay_discover --bundle outputs/private-discover-bundle.json --out outputs/private-discover-result.json` executes the actual Discover supervisor and its child Validate supervisors without constructing live clients or cache. It substitutes recorded dependency responses and uses a bounded in-memory M2 run graph. It does not rerun scorer semantics or the verdict service implementation.

The private bundle contains the captured `source_commit`, fresh QUEUED Discover `initial`, `children` (up to three original QUEUED snapshots returned by the first child creation requests), ordered dependency-only `records` as TraceRecord objects, explicit `token_budget` and `hard_token_limit`, and `expected`. Expected has `parent` and `children` (keyed by every created child run ID); each outcome contains exactly `status`, `result`, `discovery` and `error`. Optional `actions` use the same recorded aware times/responses as Validate replay, with one initial execution and at most seven continuations. The offline clocks are substituted for both supervisors. Do not edit recorded times to force an approval or expiry.

Each tool observation retains its actual parent/child run ID and owner. Order the dependency rows as they were observed; do not merge trace pages by local step number across different runs. The replay accepts only complete, credential-free kb/ideation/validators/verdict tool-call rows, with unique (run, step) pairs. The active run must match each dependency call, and the exact method/path/body/params must match. Every recorded call and child snapshot must be consumed; caught workflow failures cannot hide a mismatch.

The run graph validates owned profile/request identity, idempotent child creation, expected state updates, child verdict/scoring snapshot identity and terminal candidate references. A declined child can remain listed as a hypothesis with its actual declined status and no verdict, matching the application contract. This never creates a GO for that child. No authentication routes, database or live HTTP fallback exist in the replay store.

Fresh capture is required: retain the original initial snapshots and all necessary dependency responses when the run executes. Ordinary existing M13 pages may omit the initial Discover KB response or child creation snapshots. Do not fabricate them or rewind an old terminal snapshot and claim it was observed QUEUED. Raw bundles include private profile/source/model data and remain under ignored outputs. The CLI requires the exact clean source commit, a new output file and a bundle no larger than 10 MiB; at most 100 dependency calls are accepted.

Fixtures cover an empty shortlist, complete one/two-child graphs, parent approval decline/expiry, child clarification and decline, timeouts, malformed replies and poisoned attribution, with HTTP/socket/Redis construction blocked. These prove state-machine reproducibility, not model quality, byte-exact event timing or production scheduling. Discover cache, M2 transport/database failures and what-if/challenge entry-point replay remain excluded.


Replay request, cache-write and terminal-outcome comparisons use canonical JSON rather than Python dictionary equality. Object key order is ignored, but numeric representation, booleans, list order and nested string whitespace are preserved: a recorded true cannot match 1. This is JSON-value matching, not a claim about byte-identical HTTP encoding. Non-finite/non-JSON values cannot establish a match.


## Challenge and what-if revision replay

`python -m jobs.replay_revision --bundle outputs/private-revision-bundle.json --out outputs/private-revision-result.json` executes the actual Challenge or Validate supervisor for a fresh, already-created revision. The bundle contains `source_commit`, `initial` (the original QUEUED revision snapshot), `base` (the owned completed Validate snapshot), `base_evaluation` (its original ScoredEvaluation, required for a challenge; null is allowed for what-if), dependency-only `records`, `expected`, explicit token budgets and optional recorded `actions`.

Expected contains exactly status, result, error and evaluation, including null when no new scoring snapshot was saved. Replay compares the complete new snapshot, including challenge status, original scores and accepted objections. The base snapshot is immutable. Owner/idea identity, later version, base verdict/scoring identity, unchanged challenge profile/idea and known cited evidence are checked. What-if intentionally permits a revised idea and current saved profile. A later version need not be adjacent: other saved versions may exist. This consumes a captured revision; it does not recreate M2 version allocation or test request idempotency.

Fresh captures must preserve the original initial revision and base scoring data; do not rewind terminal runs, invent missing data, or substitute a redacted model result. Complete critic and verdict replies are needed even where normal trace collectors omit them. At most 100 complete owned tool-call rows and eight execution/decision actions are accepted. The CLI requires the exact clean source commit, a new output path and a bundle under 10 MiB. Keep private profiles, source excerpts, model replies and output snapshots under ignored outputs; no credentials belong in a bundle.

Fixtures cover accepted, defended, unverified, malformed and timed-out critic results; approval, decline and expiry; what-if; changed owners, base/version/profile/evidence; incomplete/extra calls and structured secrets. HTTP/socket/Redis construction is blocked in replay tests. These are state-machine reproducibility checks, not semantic model validation. A separate actual local unverified-challenge capture is retained in docs/evidence/agentops/live-unverified-challenge-replay.json. A separate actual capacity-gated what-if replay (1,000 to 900 person-hours) also matched, retaining the original run and complete reevaluated snapshot; see docs/evidence/agentops/live-whatif-replay.json. Accepted-objection live replay, cache/TTL expiry, M2 creation/database failures and production scheduling remain outside this evidence.


## Actual Redis expiry verification

The bounded native diagnostic executed the deployed RedisCache adapter inside the fixed project supervisor pod against its configured Redis service. A unique two-second key was a hit with 1,997ms initial PTTL, then absent after 2.014 seconds of polling; a separate 30-second control key remained readable. Both diagnostic keys were deleted and verified absent. No student keys were enumerated, no real cached data was read, and no model/hosted call occurred. Normalized adapter source hash matched the local implementation; the source commit and actual deployed supervisor image are retained in docs/evidence/agentops/live-redis-expiry.json. This establishes adapter/server expiry on two diagnostic keys, not workflow load, all cache invalidation or replay of Redis itself.

Reproduce from a clean project checkout with `python -m scripts.redis_expiry_probe --out outputs/NEW`. The helper only uses scd-idea-generator/idea-validator and the orchestrator deployment; credentials remain in the pod environment and are never printed. A foreign Redis hostname or colliding key aborts before writing/deleting keys. Existing/non-output destinations are rejected.
## Student dashboard observation counters

The history dashboard displays the existing owner-scoped counters for used/unavailable fallbacks, approval requests, recorded approvals/declines and blocked instructions. Missing or invalid counters display unmeasured; measured zero remains zero. Refresh removes old values before requesting new data, so an error cannot leave a stale successful count on screen. These counters reflect stored observations, not proof that all events were collected. The resolved populated-observation screenshot remains unchanged; no collector changes were made.


## Explicit workflow decision observations

Fresh workflow traces now populate approval requested/approved/declined from structured server events. Validate, Discover and Challenge declines include explicit false decisions, and approval pauses include a requested marker. Human-readable message text is never parsed to infer a decision. Actual model-directed idea/objection rejection records injection_blocked=true without copying the rejected instructions into its decision trace. This covers these input guards, not every upstream source sanitizer.

Each recorded validator response emits one fallback decision per role when its returned summary explicitly supplies used/unavailable/not_needed, including unavailable fallbacks with no provider attempts. The metrics aggregator counts these decision observations as well as legacy flagged calls; monetary costs still count only call records. No LLM attempt or price is invented from a fallback summary. Old immutable traces are not rewritten, so historical counts may be incomplete. Component/dashboard counters remain limited to stored observations.
