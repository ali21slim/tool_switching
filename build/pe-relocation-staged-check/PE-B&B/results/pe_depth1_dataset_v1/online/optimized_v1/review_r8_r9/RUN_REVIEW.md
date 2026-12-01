# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 24 attempted, 24 complete, 0 censored
- Charged wall time 0.658 seconds
- Complete vectors per charged hour 131299.2

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 8 | 6 | 6 | 0 | 0.0002817 | 0.00050545 | 0.00065755 | 0.000719875 |
| 10 | 9 | 6 | 6 | 0 | 0.00155045 | 0.0020125 | 0.00244365 | 0.00263613 |
| 15 | 8 | 6 | 6 | 0 | 0.0008262 | 0.00114948 | 0.00160435 | 0.00177977 |
| 15 | 9 | 6 | 6 | 0 | 0.0040595 | 0.0058394 | 0.0072391 | 0.00783055 |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
