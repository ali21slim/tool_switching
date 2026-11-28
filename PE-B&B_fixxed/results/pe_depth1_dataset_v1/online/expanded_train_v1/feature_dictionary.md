# PE E11 pre-child features

Feature version `pe_state_candidate_v1`.
Schema SHA-256 `838775f91ff3b3e1b29a323e263d70ba4c1ba6db4482e10ad47ff6c939f6300e`.
Each row is an unnormalized int64 vector, aligned with the frozen reference order.

1. `n` — Original job count
2. `m` — Original tool count
3. `c` — Magazine capacity
4. `prefix_length` — Number of jobs in the ordered prefix
5. `r` — Number of remaining jobs
6. `tool_count` — Tools required by this candidate
7. `last_job_overlap` — Required tools shared with the last prefix job, zero at root
8. `prefix_union_overlap` — Required tools in the union of all prefix job requirements
9. `last_magazine_overlap` — Required tools loaded in the prefix-only KTNS last magazine, zero at root
10. `missing_tools` — Required tools absent from the prefix-only last magazine
11. `reference_rank` — Zero-based rank among remaining jobs in the fixed published reference order
12. `remaining_shared_uses` — Sum over required tools of their frequency in other remaining jobs
13. `prefix_objective` — KTNS objective of the current prefix
14. `parent_l4` — L4 at the branching parent
15. `incumbent_objective` — Current feasible incumbent objective before exploring children
16. `root_l4` — Distinct used tools minus capacity, floored at zero
