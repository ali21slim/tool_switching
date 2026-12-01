# PE Depth-1 run review

- Stop reason STOP_AFTER
- Committed vectors 16 attempted, 16 complete, 0 censored
- Charged wall time 0.945 seconds
- Complete vectors per charged hour 60961.6

| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 4 | 2 | 2 | 0 | 0.0011867 | 0.0017473 | 0.00208366 | 0.00219578 |
| 10 | 5 | 2 | 2 | 0 | 0.0003368 | 0.0004195 | 0.00046912 | 0.00048566 |
| 10 | 6 | 2 | 2 | 0 | 0.00035505 | 0.000387775 | 0.00040741 | 0.000413955 |
| 10 | 7 | 2 | 2 | 0 | 0.00063605 | 0.000924325 | 0.00109729 | 0.00115495 |
| 15 | 4 | 2 | 2 | 0 | 0.0001017 | 0.00013705 | 0.00015826 | 0.00016533 |
| 15 | 5 | 2 | 2 | 0 | 0.0001089 | 0.0001515 | 0.00017706 | 0.00018558 |
| 15 | 6 | 2 | 2 | 0 | 0.00073315 | 0.000792025 | 0.00082735 | 0.000839125 |
| 15 | 7 | 2 | 2 | 0 | 0.001289 | 0.0018595 | 0.0022018 | 0.0023159 |

Each cost counts the captured parent and its full continuation. The forced child goes first once. The remaining siblings and all descendants use published PE reference order. Censor times count toward charged wall time. Percentiles use completed vectors.
