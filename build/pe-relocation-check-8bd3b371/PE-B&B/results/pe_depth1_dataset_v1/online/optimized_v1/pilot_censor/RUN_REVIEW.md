# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 4 attempted, 0 complete, 4 censored
- Charged wall time 1.751 seconds
- Complete vectors per charged hour 0.0

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 7 | 2 | 0 | 1 | — | — | — | — |
| 15 | 7 | 2 | 0 | 1 | — | — | — | — |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
