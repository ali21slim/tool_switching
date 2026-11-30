# Learned branching safety

The native student loader verifies format version, policy, feature dimension and the exact order of schema names. It checks finite parameters and valid tree edges. The scorer checks feature shape and finiteness. Candidate selection requires one finite score per distinct nonnegative candidate and a published choice within the candidate set. The PI traversal verifies that the returned job is in range and unscheduled before insertion. Optimized PE verifies that the supplied child ordering is a permutation of the remaining jobs. Router PE rotates a validated first child into the published order and visits every child.

The exact search ignores scores for pruning. Paper PI inserts the selected remaining job at every position, and PE still enumerates the full child partition. Published ties and the existing model feature schemas are retained.

The normal learned experiment is strict. Model load and inference errors end the learned invocation with an error. Callers can explicitly set `strict_learned=false` in the active native PI, optimized PE and canonical router paths. This uses the deterministic published branch on an inference failure or the published policy when the artifact cannot load. Output records `learned_fallback_count`, `learned_fallback_reason`, `learned_policy_degraded` and actual successfully scored decisions. Time and allocation errors remain resource failures.

Verification used deterministic native linear artifacts for both algorithms, a missing artifact, and finite parameters that deliberately overflowed during scoring. Strict runs rejected the overflow and fallback runs produced independently verified optimal witnesses. Native tests also compared exactness with reversed and deterministic alternative branch orders.
