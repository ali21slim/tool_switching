# Tool Switching Project Summary

Snapshot of the repository and saved experiment results on 29 November 2026.

## Research goal

The project studies the single-machine tool switching problem (SSP). Each job requires a set of tools, and the machine magazine has limited capacity. The objective is to find a job order that minimizes tool insertions after the initial free loading. For a fixed order, Keep Tool Needed Soonest (KTNS) computes the switching cost.

The project investigates two ways to speed up exact branch-and-bound. The first learns which job to branch on within a solver. The second learns which exact solver to run after a shared preprocessing stage. The implementation uses C++17 for search and Python for benchmark preparation, data collection, auditing, training, and evaluation. The benchmark catalog contains 1,730 records across Yanasse, Crama, Catanzaro, and Mecler. [Benchmark catalog](PI-B%26B/data/catalog.csv)

## PI-B&B · Partial insertion

PI selects a remaining job and branches over every insertion position in the current partial order. Early experiments tested TSB and MLSB lookahead, stronger initial solutions, and an exact branching oracle. MLSB reduced node counts on some instances, but its evaluation overhead hurt runtime. Deterministic multistart was a competitive low-cost initializer. In a fixed-optimum experiment on 77 selected states, the Depth-1 teacher cut PI's node count by 66.96%. The first MLP student increased the node count by 47.79% on 18 held-out states. [Early experiment summary](PI-B%26B/tool_switching_summary.md) · [Depth-1 comparison](PI-B%26B/results/pi_depth1_large_batch_v1/REPORT.md)

The later online teacher collected labels along searches that start from a feasible incumbent and improve it during search. For each saved state, it tries each remaining job as the next insertion decision and counts the nodes in the resulting continuation under published PI. The E11 audit retained **39,373 distinct complete states** and split them by original instance. Published PI was among the minimum-cost choices in 79.68% of states. [PI E11 audit](PI-B%26B/results/pi_depth1_dataset_v1/e11_audit/REPORT.md)

Four students trained on that audited dataset: a linear ranker, XGBoost, Extra Trees, and an MLP. All four and published PI proved all 100 held-out instances. **XGBoost had the lowest total elapsed time, 431.9 seconds versus 965.6 for PI.** Its paired geometric-mean speedup was 1.126×, and the 12 instances with 15 jobs accounted for most of the total time saved. On a separate 14-instance cross-size benchmark, XGBoost and MLP each proved 5 cases versus 2 for PI. Eight cases timed out under all three policies, including the sole 30-job case. [Student benchmark](PI-B%26B/results/pi_depth1_students_v1/REPORT.md) · [Cross-size benchmark](PI-B%26B/results/pi_depth1_cross_size_2h_v1/REPORT.md)

A later balanced collection targeted states with 10–13 remaining jobs. Its saved training manifest references **26,162 eligible states across 755 original IDs**, including 6,998 new balanced-campaign vectors. The student benchmark above used the earlier E11 dataset. [Balanced PI run review](PI-B%26B/results_1/pi_depth1_dataset_v1/online/balanced_15h_v1/RUN_REVIEW.md)

## PE-B&B · Prefix extension

PE extends the current prefix by appending a job. The native implementation includes the published lower bound and dominance rules and was checked against exhaustive small instances and the exact PI solver. The PE Depth-1 teacher moves each legal child to the front in turn, then counts visits in the replay of the captured parent subtree. It uses the saved incumbent and the published order for all other choices. [PE implementation report](PE-B%26B/results/pe_bb_implementation_v1/IMPLEMENTATION_REPORT.md) · [PE E11 pilot audit](PE-B%26B/results/pe_depth1_dataset_v1/e11_audit/REPORT.md)

The pilot audit covered 72 unique states from four originals. The older fixed-quota expansion collected 6,660 complete vectors. The local balanced run then added **56,150 complete vectors** targeting 10–13 remaining jobs and recorded 401 censored attempts. Its summary lists **60,594 eligible labels** after including 4,444 eligible historical vectors. The saved run reached its time budget and marks training readiness as `PENDING_E11_REVIEW`. [Balanced PE protocol](PE-B%26B/BALANCED_GENERATION.md) · [Saved balanced run summary](PE-B%26B/results/pe_depth1_dataset_v1/online/balanced_v1/summary.json)

## C-B&B router · Choosing PI or PE

The router runs short PE and PI-H stages and can use enriched hybrid genetic search (HGS) to improve the incumbent. If preprocessing leaves a case unresolved, the published rule selects PE when `UB - (m - c)` is at most 4 and PI otherwise, where `m` is the number of tools and `c` is magazine capacity. The collection pipeline independently replays PI and PE from the same verified snapshot under common 10-, 30-, or 120-second caps. Double timeouts provide no solver preference. [Router implementation report](router/IMPLEMENTATION_REPORT.md) · [Snapshot schema](router/POST_PREPROCESS_SCHEMA.md)

The first enriched-HGS readiness run yielded 18 audited pairs and 17 identifiable preferences. The HGS-free diagnostic yielded 35 pairs and 27 preferences under a separate protocol. The v3 documentation records a historical enriched v2 campaign with 311 pairs. The current v3 launcher reports 902 eligible originals under stricter, PI-aligned enrollment and uses a separate archive. The current checkout has no `router/results/` directory, so its router outcomes are documented here from the checked-in reports. The v3 documentation records a dry run and a reduced-cap smoke test. [Enriched pilot](router/TRAINING_READINESS.md) · [HGS-free diagnostic](router/ROUTER_EXPANSION_RECONCILIATION.md) · [Current v3 protocol](router/EXPANDED_PI_STYLE_GENERATION.md)

## Where to start

| Area | Entry points |
| --- | --- |
| PI builds, tests, and benchmark preparation | [PI README](PI-B%26B/README.md) |
| PE builds, collection, and verification | [PE README](PE-B%26B/README.md) · [Balanced PE runner](PE-B%26B/scripts/run_pe_depth1_balanced.py) |
| Router collection, audit, and training | [Readiness runner](router/run_router_readiness.py) · [E11 audit runner](router/run_router_e11.py) · [Training runner](router/train_router_xgboost.py) |

The main open evaluations are to benchmark PI students trained on the balanced extension, finish the balanced PE E11 audit and evaluate PE students, and assess whether a learned router improves end-to-end runtime against the published threshold on held-out originals. Use the campaign manifests and committed stream boundaries when comparing runs. They record the eligible labels, frozen splits, and solver or timing protocol for each dataset.
