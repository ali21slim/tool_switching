# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 48 attempted, 48 complete, 0 censored
- Charged wall time 1.746 seconds
- Complete vectors per charged hour 98977.4

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 4 | 6 | 6 | 0 | 3.92e-05 | 7.1375e-05 | 9.9e-05 | 0.00011065 |
| 10 | 5 | 6 | 6 | 0 | 5.075e-05 | 0.000124325 | 0.0003147 | 0.00039935 |
| 10 | 6 | 6 | 6 | 0 | 0.0001916 | 0.000280625 | 0.0004223 | 0.00048505 |
| 10 | 7 | 6 | 6 | 0 | 0.0005845 | 0.00071915 | 0.00093015 | 0.00102047 |
| 15 | 4 | 6 | 6 | 0 | 7.41e-05 | 0.0001372 | 0.0001482 | 0.00014845 |
| 15 | 5 | 6 | 6 | 0 | 7.245e-05 | 0.00020765 | 0.0003089 | 0.00033965 |
| 15 | 6 | 6 | 6 | 0 | 0.00011365 | 0.000186925 | 0.0005502 | 0.0007267 |
| 15 | 7 | 6 | 6 | 0 | 0.0005663 | 0.0007239 | 0.0012124 | 0.00143495 |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
