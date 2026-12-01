# Bounded ideation and claim judgement adapter

The internal M10 `/agent` route accepts only `ideate` and `critique`. Hypotheses cite exact excerpts from distinct real evidence; generated effort estimates are rejected. Claim judgements must cover every supplied claim and may cite only its requested evidence. Unsupported judgements explicitly abstain. Both operations share the four-slot scoring concurrency limit, have a finite timeout, retry invalid output once with the unchanged prompt, and reject oversized contexts instead of silently truncating them.

These checks verify attribution and output structure. An exact excerpt does not establish semantic entailment or real-world truth. A model can still misjudge a claim; held-out evaluation remains required. No generated output is a deterministic verdict. No hosted provider is configured, so exhausted retries return an explicit error.

This is an adapter foundation, not completed M8/M12: bounded debate, candidate revisions, parent/child orchestration, UI wiring, aggregate run budgeting, deployment and real-model acceptance are still pending. It must not be enabled for student Discover until the supervisor reserves the complete operation budget and handles abstentions.
