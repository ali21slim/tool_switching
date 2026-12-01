# Collection efficiency

The first 261 original training replay attempts contained 236 complete vectors. The replay workers spent 4,543 seconds across roughly 3,114 elapsed seconds, for an estimated 73% occupancy across the two allocated slots. The estimate uses request file timestamps and recorded worker durations. Replay at r=12 and r=13 accounted for 85% of worker time in that sample.

On eight committed training states with r=10–13, the repository's optimized targeted replay matched every candidate node count, ties, selected jobs, and features. The median paired wall-time speedup was 30.7×. Total wall time over the eight fixtures fell by 46.3×. These measurements were taken during collection on a small, bounded selection of previously complete cases.

The optimized teacher also finished all four sampled r=12–13 states that had been censored by the original collector. It matched all 22 candidate costs that the original collector had already completed on those states. The additional candidate costs have no completed original comparison. The optimized deployment entry point subsequently matched 24 complete saved vectors across all r=2–13 buckets under the same eight-worker resource envelope used for the revised collection.

The production migration retains the original snapshots, captures, locked rosters, end-to-end deadline, cumulative worker budget, and per-vector caps. It replays all selected labels using a single optimized build in an isolated dataset directory. The revised scheduler prioritizes the highest buckets and refills worker slots when they become available. Eight optimized replay workers reserve up to 2 GiB each while the canonical preprocessing and timed solver settings retain their original memory limits.

[Completed fixture measurements](collection-efficiency/pilot/report.json) · [Censored fixture measurements](collection-efficiency/censored/report.json) · [Optimized collector parity](optimized-collector-parity.json) · [Frozen optimized configuration](../configs/collection-optimized-frozen.json)
