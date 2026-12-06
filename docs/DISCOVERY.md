# Discover result persistence

Discover proposals are hypotheses, not verdicts. A completed parent stores a typed `discovery` payload with at most three candidates, at most three debate rounds, cited real evidence and a separate Validate run ID for each candidate. Its ordinary `result` remains empty. Empty results explain missing evidence.

The store rejects unknown evidence IDs, synthetic evidence, duplicate child links, unfinished children, foreign owners, and mismatched idea/profile snapshots. Each linked child must be a terminal Validate run. The orchestrator must rank completed child results; the storage contract does not itself generate ideas, critique claims or calculate ranking.

Migration 002 adds nullable JSON `runs.discovery` and preserves existing runs. Readiness follows the migration head. Tests upgrade an existing 001 database and check ownership and transition constraints.

Deployment is pending: back up PostgreSQL outside Git, deploy compatible gateway/client readers before the store, then allow the store to migrate. Old images expecting schema 001 are not a verified rollback target after migration. No cluster execution or complete Discover acceptance is claimed by this change.
