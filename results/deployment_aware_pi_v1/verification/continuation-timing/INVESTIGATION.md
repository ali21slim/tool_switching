# Continuation timing investigation

The handoff contained 818 of 912 committed additional solver measurements. Scanning all committed validation, primary and repeat records found nine primary watchdog overruns and one additional repeat overrun. Each record has watchdog reason `timeout` and exit code 137. Several workers had emitted status records before termination. The audit did not find an affected validation measurement, so the validation-selected thresholds remain the decision record for all test comparisons.

| Cohort | Original | Run | Stage | Cap (s) | Observed (s) |
| --- | --- | --- | --- | ---: | ---: |
| Cross-size | L10-5 | Primary | Preprocess | 60 | 16,505.53 |
| Cross-size | L18-3 | Primary | C0 | 180 | 346.33 |
| Cross-size | L18-3 | Primary | C3 | 180 | 2,831.94 |
| Cross-size | L3-4 | Primary | C3 | 180 | 190.37 |
| Cross-size | L6-7 | Primary | Preprocess | 60 | 3,454.94 |
| Cross-size | L7-1 | Primary | Preprocess | 60 | 13,519.43 |
| Historical independent | L22-9 | Primary | C4 | 300 | 1,559.88 |
| Fresh | L1-4 | Primary | C0 | 180 | 1,484.21 |
| Fresh | L5-6 | Primary | C1 | 180 | 1,156.39 |
| Cross-size | L18-3 | Repeat 2 | C3 | 180 | 491.33 |

The supervisor compares a monotonic wall-clock deadline inside its polling loop. If Windows suspends the host, or if the supervisor cannot run, it detects an exceeded deadline when execution resumes. Timeout termination closes the Windows job, which also terminates assigned children. The elapsed interval records the entire delay. The timing records establish a late watchdog action. They contain no independent clock measuring awake time during those historical attempts, and the local Windows event-log query was denied. Host suspension and extended supervisor starvation remain possible causes. The cause cannot be determined from the surviving records.

The continuation temporarily requests that Windows stay awake while measuring and restores the prior execution state afterward. It samples `QueryUnbiasedInterruptTime` alongside monotonic wall time. The precise variant was unavailable on this host. Wall-minus-awake discrepancies greater than one second or wall measurements more than one second above the original cap are ineligible. The original budgets and measurement accounting apply.

The first controlled L22-9 C4 replacement attempt recorded 896.187 seconds elapsed and 39.351 seconds of Windows awake time under its 300-second cap. The measured gap of 856.836 seconds shows that the host was outside awake execution for most of that attempt. The initial awake lease did not prevent it. That evidence supports host suspension as an explanation for the earlier pattern, while the original measurements lack the second clock needed to confirm their cause. The attempt is preserved under the C4 correction's raw directory as `7cdab4602541490bb43ea2ab29b02fc2/invalid_timing.json`. The revised lease also requests Windows SystemRequired and ExecutionRequired power state while measuring. Timing-only failures retain the raw attempt and allow up to three fresh attempts on the same arm. The operation stops on a third consecutive failure. Qualified timeouts still count as results under the original cap.

The L22-9 PE repeat later recorded two further interruptions, with wall/awake seconds of 673.888/120.366 and 1,094.127/1.796. Its third attempt qualified. Windows reports S0 Low Power Idle with network disconnected as its supported standby mode. The continuation added a DisplayRequired lease alongside the system and execution requests, with a temporary companion lease for the repeat process that was already running. These requests are released when timed work ends. Persistent Windows power policy stays as configured.

The [anomaly inventory](anomalies.json) records source hashes, raw output sizes, and file timestamps. Replacements preserve the original bytes, reuse the valid certified preprocessing state for final-search reruns, and use a newly verified snapshot if the preprocessing measurement itself is affected. All end-to-end conditions for that original use that same snapshot. The final report compares original and corrected primary results. Repeat medians use the valid measurements for each frozen flagged original.

The machine audit found 18 physical and 18 logical cores, 47.6 GiB of RAM with roughly 22 GiB free, and about 545 GiB of free disk space. The [qualification pilot](qualification.json) ran six representative single-threaded solver arms in isolation and then with two workers. Both schedules agreed on the checked proof results. Two workers increased throughput by about 1.63×, and individual measurements shifted by as much as 35%. Solver timing remained isolated. Execution reuses completed native binaries, certified snapshots, arm records and trained model exports. Threshold sweeps are reconstructed from the matched arms. The remaining wall-clock cost primarily comes from running the approved exact solver until proof or its unchanged cap on the difficult originals.

The six isolated pilot executions took 31.041 seconds in total. The measured worker intervals accounted for 31.037 seconds, including 30.626 seconds of instrumented native search. The 0.004-second difference between the first two quantities bounds orchestration outside the measured intervals in this small pilot. Time inside the measured intervals also includes process launch, initialization and accounting. The pilot does not establish the same overhead for the shortest proofs or for all original instances.
