# M8/M12 bounded debate services

M8 makes at most three model operations: one proposal call, one Gap Analyst premise check and one Skeptic premise check. This is one early-stopping debate round, within the three-round maximum. There is no unlimited revision loop. Every survivor remains a hypothesis and still requires its own normal M9/M11 Validate run before a student may see a verdict.

M12 checks every requested claim and rechecks exact citation attribution. A contradiction at confidence >=0.7 drops a proposal with its attributed reason. Insufficient evidence, a low-confidence judgement or an unavailable critic withholds the hypothesis and records missing evidence; it is not presented as an evidence-backed rejection. Model judgements are fallible and are not human labels.

M8 requires a supervisor allowance covering 49,152 tokens (three operations, each with an 8,192-token upper bound and at most two attempts). It refuses to call a model without that reservation and records reported usage and role completion. The M3 supervisor must account for this reservation and later child Validate reservations together. The service is internal and authenticated.

The modules have separate images. Kubernetes/Compose wiring, M3 parent/child checkpoints, student UI and actual integrated acceptance are pending; these services are not yet deployed or exposed through student Discover. Their tests use explicit model/transport fixtures and do not measure semantic accuracy.
