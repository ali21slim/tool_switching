# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 48 attempted, 48 complete, 0 censored
- Charged wall time 2.101 seconds
- Complete vectors per charged hour 82240.8

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 4 | 6 | 6 | 0 | 2.805e-05 | 4.1025e-05 | 4.925e-05 | 5.1725e-05 |
| 10 | 5 | 6 | 6 | 0 | 4.23e-05 | 0.000104 | 0.0001847 | 0.00021775 |
| 10 | 6 | 6 | 6 | 0 | 9.24e-05 | 0.000328575 | 0.0004699 | 0.0005076 |
| 10 | 7 | 6 | 6 | 0 | 0.0001415 | 0.000203625 | 0.0006674 | 0.00088985 |
| 15 | 4 | 6 | 6 | 0 | 4.265e-05 | 6.32e-05 | 0.00011975 | 0.000145175 |
| 15 | 5 | 6 | 6 | 0 | 9.56e-05 | 0.000131775 | 0.000161 | 0.00017285 |
| 15 | 6 | 6 | 6 | 0 | 0.00025415 | 0.000503425 | 0.00053185 | 0.000537625 |
| 15 | 7 | 6 | 6 | 0 | 0.0010744 | 0.00121697 | 0.00146635 | 0.00156947 |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
