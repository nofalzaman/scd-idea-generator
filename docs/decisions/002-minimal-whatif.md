# ADR 002: Minimal what-if through constrained numerical optimization

Status: Accepted for implementation, pending student review.

Context: A small threshold gap may be repaired by several dimensions; arbitrarily proposing +1 to every
score is neither minimal nor an observed improvement. BORDERLINE cards also need a way to quantify headroom.

Options: Fixed canned advice; enumerate a coarse grid; solve the six-variable linear constraints.

Decision: Use the pinned SciPy/HiGHS linear solver to minimize total upward score change. Ordinary non-GO
cards target GO; an already-GO but BORDERLINE card targets GO across all 14 sensitivity variants. Include
floor and duplicate constraints. The least-confident learning score's clipped-minus-one case is solved in
both linear regions. Round improvements upward at 1e-8 and recheck the proposal using the same engine.

Why: This computes a numerical minimum within solver tolerance without an LLM or an exponentially growing
grid. No unknown score, unsupported confidence or legal blocker is repaired by invented evidence.

Cost: A numerical dependency in M11. Minimal numerical change is not a guarantee that collecting the necessary
evidence is easy. A suggestion is explicitly hypothetical; applying it must rerun scorers and create version 2.

AI use: Codex implemented the solver and tests. Student review of the decision and examples remains pending.
