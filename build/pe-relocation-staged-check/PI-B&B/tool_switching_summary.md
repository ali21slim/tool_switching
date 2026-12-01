# Tool Switching Project Summary

Updated: 17 November 2026. Based on the saved experiment reports and results in this repository.

## What the project is about

We study the **single-machine tool switching problem (SSP)**: choose a job order that minimizes tool insertions into a magazine with limited capacity. Initial magazine loading is free. For a fixed job order, KTNS computes the switching cost.

The research goal is to make exact branch-and-bound search more efficient, especially by choosing better jobs to branch on. We have investigated better initial solutions, handcrafted lookahead policies, exact branching oracles, and learning a cheap approximation of an expensive expert. The repository includes C++ solvers, Python experiment controllers, correctness checks, and an audited catalog of **1,730 benchmark records** across Yanasse, Crama, Catanzaro, and Mecler.

## Experiments so far

| Experiment | Main result | What we learned |
|---|---|---|
| **Baseline vs TSB vs MLSB branching** | On 80 instances, baseline solved 39, TSB 34, and MLSB 33 within 30 seconds. On 16 completed MLSB/baseline pairs with positive baseline nodes, MLSB reduced nodes by a median 32%, but took a median 8 times as long. | MLSB sometimes improves branching, but expert overhead outweighs the benefit. TSB was weak overall. A further 120-instance graph campaign found mixed MLSB outcomes and exploratory structural associations, without establishing a universal teacher. |
| **Magazine-aware Dijkstra/A*/hybrid initializers** | Each improved the returned initial bound on 30/48 instances. Ablations showed that greedy completions supplied much of the benefit; goal-only search improved none of the 20 larger cases. | Better incumbents help, but magazine-state search did not establish a clear advantage over diverse greedy construction. |
| **Initializer research V2** | A 2,688-run training screen, 144 validation runs, and 252 B&B runs were completed. On 24 validation inputs, `ms40` matched full A*'s aggregate objective (405) at about 33 ms versus 496 ms mean construction time. | **Cheap multistart is a useful reference.** Stronger initialization sometimes increased solved counts, but no initializer won uniformly. |
| **MLSB scoring, width, and depth** | Quadratic gap scoring reduced aggregate nodes by 11.66% on 13 jointly completed pairs, with zero median improvement and unchanged solved count. Top-five variants solved 12/21 versus 13/21 for top-three MLSB. | Score changes had localized benefits; broader lookahead added cost without improving solved coverage. Depth diagnostics measured discrimination, not demonstrated search improvement. |
| **Identical-job symmetry audit** | No identical jobs were found within any of the 1,730 benchmark instances. | This preprocessing idea offers no reduction on the current corpus. |
| **Published PI and exact proof-tree oracle** | After moving beyond the original simplified solver, Phase 2's oracle improved all five completed nontrivial comparisons: 35.77% aggregate node reduction. One additional case was censored. | Branch selection has real potential, but the globally optimal branching oracle is expensive. Full C-B&B reproduction remains incomplete because enriched HGS was not integrated. |
| **Depth-1 expert and first MLP student** | On 77 selected states from 30 parents, Depth-1 reduced PI nodes from 39,605 to 13,087 (**66.96%**). On 18 held-out states, teacher nodes fell 44.66%, but the trained student increased nodes from 5,152 to 7,614 (**47.79% more**; 8 wins, 10 losses). | **The teacher is promising; the first student did not generalize successfully.** These were fixed-optimum proof experiments, mostly at small remaining-job counts. |
| **Fixed-optimum datasets A1/A2** | A1 completed 60/60 labels; A2 collected 977 unique labels from 37 parents, with 10 timeouts, before its candidate source was exhausted. | Complete candidate-cost vectors are feasible to collect, but expensive at larger remaining-job counts. These datasets use a certified optimum and differ from ordinary live search. |

## Current direction: online teacher data for a cheaper learned policy

The current work moves to **real search trajectories with evolving incumbents**, starting from an ordinary feasible solution rather than supplying the known optimum. Depth-1 tries every remaining job hypothetically, follows ordinary PI afterward, and chooses the job with the smallest completed continuation count (`Q1`). It is an expensive teacher, not a globally optimal branching oracle.

The online correctness pilot completed three benchmark trajectories. A subsequent four-hour calibration attempted 22/24 selected parents and collected 1,341 labels; large instances produced none. Its formal timeout recommendation remained inconclusive, motivating a practical focus on smaller parents.

The **12-hour online generation run has already finished**. It produced **38,032 new complete labels from 842 attempted parents**, with 662 parents contributing labels. Together with the deduplicated historical online data, **39,373 distinct online states are available**. The campaign recorded 272 incomplete vectors separately; they are excluded from training labels. See the [review of the completed run](results/pi_depth1_dataset_v1/online/generation_12h_v1/RUN_REVIEW.md).

The next research step is to use these realistic labels to train and evaluate a cheaper branching policy, with original parents separated across training, validation, and test. Success must mean better completed search trees and useful end-to-end runtime after feature extraction and inference costs. **No model trained on this new online dataset has been evaluated in the saved results.**

The main limitations are uneven coverage and expensive early decisions: 84.09% of new labels have only 2–6 jobs remaining, and just 117 have 11–13 remaining. Censored vectors consumed about 65% of vector-evaluation time. Many medium-instance labels follow PI fallbacks. The generation run supplies training evidence, not a PI-versus-teacher speedup measurement or evidence of performance beyond 15-job original instances.

## Main evidence

- [Original branching campaign](results/branching_campaign_v1/REPORT.md), [graph campaign](results/graph_campaign_v2/REPORT.md), and [initializer V2](results/initializer_research_v2/REPORT.md).
- [MLSB scoring](results/mlsb_gap_scoring_v1/REPORT.md) and [top-five confirmation](results/mlsb_width5_bb_v1/REPORT.md).
- [Exact oracle Phase 2](results/paper_pi_oracle_phased_v1/phase_2/REPORT.md) and [77-state Depth-1 comparison](results/pi_depth1_large_batch_v1/REPORT.md).
- [Saved held-out student results](results/pi_depth1_mlp_campaign_v1/paired_heldout_results.csv). Student totals above are summed from this CSV; the current campaign Markdown report focuses on the teacher.
- [Online calibration review](results/pi_depth1_dataset_v1/online/instance_cap_calibration/RUN_REVIEW.md) and [12-hour generation review](results/pi_depth1_dataset_v1/online/generation_12h_v1/RUN_REVIEW.md).
