# Router snapshot schema v2

The Router records a JSON snapshot at the end of preprocessing. The snapshot contains only information available before final solver selection. The CLI prints the result envelope to stdout, and `--snapshot-out` writes the snapshot atomically to a new file outside the PI and PE projects.

| Fields | Meaning |
| --- | --- |
| `schema_version`, `variant`, `published_fidelity`, `author_parity_verified`, `fidelity_reasons` | Format and provenance. `CBB_independent_enriched_HGS` implements the paper's algorithm with documented conventions. `published_fidelity` is true for calibrated preprocessing and the frozen HGS defaults. `author_parity_verified` is false because no author trace was used. |
| `instance` | Canonical original ID, family, dimensions, capacity, binary job-by-tool matrix and SHA-256 fingerprints of the normalized content and ordered requirements. Job IDs are zero-based. |
| `status`, `proving_stage` | `ROUTE_ELIGIBLE` permits routing and has an open bound interval. `PREPROCESS_PROVEN` has `LB=UB` and ends the run without a route. |
| `witness`, `UB`, `LB`, `root_L3_empty` | Full feasible incumbent, verified switch count, certified global bound and the initial empty-sequence L3 bound. |
| `gap`, `baseline_route` | `UB - (m-c)` and the Section 7 selector at `Delta=4`. The route is null for a preprocessing proof. |
| `stages`, `PIH_TIMED_OUT`, `PIH_NONEXACT_RULE_USED` | Actual PE-short, PI-H-short and HGS statuses and timings, with proof provenance. PE-short records the input-order first candidate's UB and time when it was evaluated within its stage cap. An unsafe PI-H stage has no certified LB. HGS diagnostics include the supplied seed, objectives, population, evaluations and timing profile. HGS can close a gap against an existing bound without contributing an LB. |
| `preprocessing_wall_seconds`, `config` | Python-observed preprocessing time, short cap, HGS options and seed, engine identities and source hashes. Source hashes normalize CRLF line endings. |
| `feature_names`, `features` | The only feature projection approved by this schema. |
| `sha256` | SHA-256 of the UTF-8 sorted-key compact JSON object with this field removed. Matching content has matching hashes. A new timed run may produce different measured values and a different hash. |

The feature projection consists of `n`, `m`, `c`, `requirements_sha256`, `UB`, `LB`, `gap`, `preprocessing_wall_seconds`, `PE_short_status`, `PE_short_wall_seconds`, `PIH_short_status`, `PIH_short_wall_seconds`, `PIH_NONEXACT_RULE_USED`, `HGS_status` and `HGS_wall_seconds`. Final solver runtimes, optimal objectives, final node counts and counterfactual outcomes are present only in the result envelope when available.

Executed stages can include `cpu_seconds`, measured on the native solver thread. The paired collector reads these fields from the same snapshot. CPU time is null when unavailable, and can round to zero on a 1 ms stage. The collector's separate [feature schema](feature_schema.json) specifies its numerical inference fields and report-only metadata.

## Replay

`preprocess --variant CBB_independent_enriched_HGS --instance-id ID --snapshot-out FILE` writes a snapshot. `replay --variant CBB_independent_enriched_HGS --snapshot FILE --route force_pi` and `force_pe` reconstruct the exact solver from the same snapshot, including its verified witness, UB, LB and original matrix. Each call gets fresh native search scratch state. The CLI authenticates the catalog identity and training eligibility, then checks the snapshot hash, strict schema, source/configuration fingerprint, and KTNS witness. The worker independently checks the witness by both KTNS and IGA and verifies the certified bound against available root bounds.

The `published` route setting selects the paper's threshold rule with the configured `--delta`. The result envelope adds the threshold to the fidelity decision and identifies a non-baseline choice as `CUSTOM_PARAMETERS_CBB`. It distinguishes `PROVEN`, `PREPROCESS_PROVEN`, `ROUTE_ELIGIBLE`, `TIME_LIMIT` and `ERROR`. A watchdog timeout retains the latest verified incumbent available to the controller. When a process is forcibly stopped before emitting a node count, that count is null. Schema v1 snapshots predate the timed PE candidate and are not replayed as v2 evidence.

## Training access

Run and replay accept authenticated E11 TRAIN originals after the repository's holdout, alias, cross-size and fingerprint exclusions. An extension requires `--approved-train-extension` matching the authenticated eligibility evidence and recorded original fingerprints. The gate exposed as `--require-published-fidelity` checks `t_max=0.001`, `Delta=4` and the frozen Router HGS defaults before executing any native stage. This task produces no router labels.
