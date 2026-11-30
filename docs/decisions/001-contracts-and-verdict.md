# ADR 001: Shared validated contracts and a deterministic verdict

Status: Accepted for implementation, pending student review.

Context: Four scorer agents must produce six dimension scores without choosing a verdict. Unsupported scores and stale profiles must not silently affect a decision.

Options: Free-form agent output; duplicated per-service DTOs; shared versioned contracts with a code-only verdict engine.

Decision: Use shared Pydantic contracts, strict citation validation, explicit score abstention and a deterministic M11 driven by versioned JSON configuration mounted through a ConfigMap. Record profile, rubric and engine versions.

Reason: Enforces a single contract across services and makes hard gates, threshold edges, sensitivity and what-if independently testable. No performance or quality improvement has yet been measured.

Cost: Services must be upgraded compatibly when contracts change.

AI use: Drafted and implemented by Codex. Student acceptance remains pending.

