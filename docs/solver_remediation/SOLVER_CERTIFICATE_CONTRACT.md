# Solver certificate contract

## Standalone paper solver

`order` is a complete permutation. The solver checks its range, uniqueness and completeness, then evaluates the incumbent using IGA and KTNS. Without `order`, it constructs a witness from the input order or a feasible extension of a supplied residual state. A supplied `U` in an optimization mode must equal the incumbent objective. A mismatch returns `INVALID`.

An exact PI or PE request can supply `cutoff` separately. The search prunes at the smaller of the cutoff and the verified incumbent objective. The returned `objective` and `optimal_order` still describe the feasible incumbent. `cutoff_certified` means the completed search established that the requested scope has no order strictly below that cutoff.

PI extends a residual sequence by insertion and retains it as a subsequence. The residual includes the published seed in its original orientation. Paper PE appends jobs and retains the specified prefix in the leading positions. PE dominance is disabled for the explicitly restricted PE diagnostic path because its swaps can cross the fixed-prefix boundary. An omitted or empty prefix invokes the normal global search. The published PI reversal-symmetry seed remains the global root internally.

| Field | Meaning |
| --- | --- |
| `search_scope` | `global`, `residual_subtree`, or `fixed_bound_probe` |
| `search_complete` | The invocation completed its requested procedure |
| `subtree_search_complete` | An exact residual traversal completed under its search bound |
| `subtree_optimality_proven` | The residual search completed and the final witness attains the proof bound inside its scope |
| `global_optimality_proven` | A completed global exact search certified a verified witness |
| `proven_optimal`, `exact` | Compatibility aliases for a global certificate on this CLI |
| `incumbent_in_scope` | The returned incumbent satisfies the residual constraint, when present |
| `no_improvement_proven` | Exact completion established that no solution in scope beats the starting feasible incumbent |
| `cutoff_certified` | Exact completion established that no solution in scope is below the requested cutoff |

`SUBTREE_EXHAUSTED` can retain a feasible incumbent from outside the subtree. An optimization result retains the last verified witness on cooperative `TIME_LIMIT` or `MEMORY_LIMIT`. An allocation or external process failure can prevent emission of a structured response.

`fixed`, `frozen_dfs`, `oracle`, `naive` and `capture` retain fixed-bound semantics. Their `U` argument can be used without a witness. An accompanying order must agree with `U`. These modes expose their cutoff and completion and never issue a solution certificate. Probe consumers should use the mode-specific completion fields and node or candidate counts.

## Other consumers

The optimized PE CLI and canonical router expose `global_optimality_proven` alongside `optimality_proven`. The optimized PE library reports `SubtreeComplete` for residual replay. The router uses C-B&B preprocessing evidence to construct a feasible global incumbent, then searches the full instance in either arm. The Python router verifies snapshot identity and configuration. Native replay independently checks the witness, objective and evidentiary lower bound.

Fresh PI data generation reads `global_optimality_proven` for parent certification. Completed fixed-bound probes remain inputs to candidate-count comparisons. Archived outputs retain their recorded field values and original provenance rules.
