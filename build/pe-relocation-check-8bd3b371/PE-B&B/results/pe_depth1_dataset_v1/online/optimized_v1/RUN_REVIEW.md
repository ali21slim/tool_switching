# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 48 attempted, 48 complete, 0 censored
- Charged wall time 1.602 seconds
- Complete vectors per charged hour 107841.0

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 4 | 6 | 6 | 0 | 1.5e-05 | 2e-05 | 2.57e-05 | 2.84e-05 |
| 10 | 5 | 6 | 6 | 0 | 1.97e-05 | 2.8225e-05 | 4.46e-05 | 5.215e-05 |
| 10 | 6 | 6 | 6 | 0 | 5.155e-05 | 8.7475e-05 | 0.0001161 | 0.0001248 |
| 10 | 7 | 6 | 6 | 0 | 9.405e-05 | 0.0001446 | 0.0002082 | 0.00023845 |
| 15 | 4 | 6 | 6 | 0 | 3.25e-05 | 4.65e-05 | 5.895e-05 | 6.3575e-05 |
| 15 | 5 | 6 | 6 | 0 | 5.015e-05 | 9.115e-05 | 0.0001223 | 0.0001312 |
| 15 | 6 | 6 | 6 | 0 | 8.565e-05 | 0.000172175 | 0.00031755 | 0.000384325 |
| 15 | 7 | 6 | 6 | 0 | 0.00033145 | 0.00050215 | 0.00061905 | 0.000658525 |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
