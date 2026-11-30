# Balanced online Depth-1 training expansion

Invocation 3 stopped with **TIME_LIMIT**. The active cumulative waterline was **2,000** per bucket. This invocation completed **5,278** new distinct vectors and censored **296** probes.

The invocation limit was 36000 s, including startup, collection, evaluation, worker shutdown and reporting. The final timing ledger is `budget.json`.

## Cumulative coverage

| r | Initial | Added | Final |
| --- | --- | --- | --- |
| 2 | 5172 | 0 | 5172 |
| 3 | 9074 | 0 | 9074 |
| 4 | 8611 | 0 | 8611 |
| 5 | 5968 | 0 | 5968 |
| 6 | 4196 | 0 | 4196 |
| 7 | 2887 | 0 | 2887 |
| 8 | 2005 | 0 | 2005 |
| 9 | 1007 | 0 | 1007 |
| 10 | 912 | 1088 | 2000 |
| 11 | 1000 | 1000 | 2000 |
| 12 | 225 | 1775 | 2000 |
| 13 | 120 | 1415 | 1535 |

## Coverage by original size and family

| Original jobs | Family | r | Initial | Added | Final |
| --- | --- | --- | --- | --- | --- |
| 8 | Yanasse | 2 | 1815 | 0 | 1815 |
| 8 | Yanasse | 3 | 2389 | 0 | 2389 |
| 8 | Yanasse | 4 | 1505 | 0 | 1505 |
| 8 | Yanasse | 5 | 581 | 0 | 581 |
| 8 | Yanasse | 6 | 251 | 0 | 251 |
| 8 | Yanasse | 7 | 0 | 0 | 0 |
| 8 | Yanasse | 8 | 0 | 0 | 0 |
| 8 | Yanasse | 9 | 0 | 0 | 0 |
| 8 | Yanasse | 10 | 0 | 0 | 0 |
| 8 | Yanasse | 11 | 0 | 0 | 0 |
| 8 | Yanasse | 12 | 0 | 0 | 0 |
| 8 | Yanasse | 13 | 0 | 0 | 0 |
| 9 | Yanasse | 2 | 2595 | 0 | 2595 |
| 9 | Yanasse | 3 | 5195 | 0 | 5195 |
| 9 | Yanasse | 4 | 4270 | 0 | 4270 |
| 9 | Yanasse | 5 | 1846 | 0 | 1846 |
| 9 | Yanasse | 6 | 608 | 0 | 608 |
| 9 | Yanasse | 7 | 249 | 0 | 249 |
| 9 | Yanasse | 8 | 0 | 0 | 0 |
| 9 | Yanasse | 9 | 0 | 0 | 0 |
| 9 | Yanasse | 10 | 0 | 0 | 0 |
| 9 | Yanasse | 11 | 0 | 0 | 0 |
| 9 | Yanasse | 12 | 0 | 0 | 0 |
| 9 | Yanasse | 13 | 0 | 0 | 0 |
| 10 | Catanzaro | 2 | 105 | 0 | 105 |
| 10 | Catanzaro | 3 | 136 | 0 | 136 |
| 10 | Catanzaro | 4 | 261 | 0 | 261 |
| 10 | Catanzaro | 5 | 265 | 0 | 265 |
| 10 | Catanzaro | 6 | 158 | 0 | 158 |
| 10 | Catanzaro | 7 | 70 | 0 | 70 |
| 10 | Catanzaro | 8 | 39 | 0 | 39 |
| 10 | Catanzaro | 9 | 0 | 0 | 0 |
| 10 | Catanzaro | 10 | 0 | 0 | 0 |
| 10 | Catanzaro | 11 | 0 | 0 | 0 |
| 10 | Catanzaro | 12 | 0 | 0 | 0 |
| 10 | Catanzaro | 13 | 0 | 0 | 0 |
| 10 | Crama | 2 | 108 | 0 | 108 |
| 10 | Crama | 3 | 185 | 0 | 185 |
| 10 | Crama | 4 | 425 | 0 | 425 |
| 10 | Crama | 5 | 340 | 0 | 340 |
| 10 | Crama | 6 | 196 | 0 | 196 |
| 10 | Crama | 7 | 79 | 0 | 79 |
| 10 | Crama | 8 | 37 | 0 | 37 |
| 10 | Crama | 9 | 0 | 0 | 0 |
| 10 | Crama | 10 | 0 | 0 | 0 |
| 10 | Crama | 11 | 0 | 0 | 0 |
| 10 | Crama | 12 | 0 | 0 | 0 |
| 10 | Crama | 13 | 0 | 0 | 0 |
| 10 | Yanasse | 2 | 147 | 0 | 147 |
| 10 | Yanasse | 3 | 157 | 0 | 157 |
| 10 | Yanasse | 4 | 203 | 0 | 203 |
| 10 | Yanasse | 5 | 236 | 0 | 236 |
| 10 | Yanasse | 6 | 175 | 0 | 175 |
| 10 | Yanasse | 7 | 74 | 0 | 74 |
| 10 | Yanasse | 8 | 38 | 0 | 38 |
| 10 | Yanasse | 9 | 0 | 0 | 0 |
| 10 | Yanasse | 10 | 0 | 0 | 0 |
| 10 | Yanasse | 11 | 0 | 0 | 0 |
| 10 | Yanasse | 12 | 0 | 0 | 0 |
| 10 | Yanasse | 13 | 0 | 0 | 0 |
| 15 | Catanzaro | 2 | 152 | 0 | 152 |
| 15 | Catanzaro | 3 | 438 | 0 | 438 |
| 15 | Catanzaro | 4 | 894 | 0 | 894 |
| 15 | Catanzaro | 5 | 1056 | 0 | 1056 |
| 15 | Catanzaro | 6 | 1072 | 0 | 1072 |
| 15 | Catanzaro | 7 | 1125 | 0 | 1125 |
| 15 | Catanzaro | 8 | 837 | 0 | 837 |
| 15 | Catanzaro | 9 | 375 | 0 | 375 |
| 15 | Catanzaro | 10 | 107 | 11 | 118 |
| 15 | Catanzaro | 11 | 93 | 0 | 93 |
| 15 | Catanzaro | 12 | 27 | 10 | 37 |
| 15 | Catanzaro | 13 | 10 | 0 | 10 |
| 15 | Crama | 2 | 135 | 0 | 135 |
| 15 | Crama | 3 | 427 | 0 | 427 |
| 15 | Crama | 4 | 664 | 0 | 664 |
| 15 | Crama | 5 | 1010 | 0 | 1010 |
| 15 | Crama | 6 | 1294 | 0 | 1294 |
| 15 | Crama | 7 | 918 | 0 | 918 |
| 15 | Crama | 8 | 619 | 0 | 619 |
| 15 | Crama | 9 | 345 | 0 | 345 |
| 15 | Crama | 10 | 118 | 9 | 127 |
| 15 | Crama | 11 | 62 | 0 | 62 |
| 15 | Crama | 12 | 14 | 6 | 20 |
| 15 | Crama | 13 | 5 | 0 | 5 |
| 15 | Yanasse | 2 | 115 | 0 | 115 |
| 15 | Yanasse | 3 | 147 | 0 | 147 |
| 15 | Yanasse | 4 | 389 | 0 | 389 |
| 15 | Yanasse | 5 | 634 | 0 | 634 |
| 15 | Yanasse | 6 | 442 | 0 | 442 |
| 15 | Yanasse | 7 | 372 | 0 | 372 |
| 15 | Yanasse | 8 | 435 | 0 | 435 |
| 15 | Yanasse | 9 | 287 | 0 | 287 |
| 15 | Yanasse | 10 | 414 | 14 | 428 |
| 15 | Yanasse | 11 | 639 | 0 | 639 |
| 15 | Yanasse | 12 | 64 | 21 | 85 |
| 15 | Yanasse | 13 | 47 | 0 | 47 |
| 20 | Yanasse | 2 | 0 | 0 | 0 |
| 20 | Yanasse | 3 | 0 | 0 | 0 |
| 20 | Yanasse | 4 | 0 | 0 | 0 |
| 20 | Yanasse | 5 | 0 | 0 | 0 |
| 20 | Yanasse | 6 | 0 | 0 | 0 |
| 20 | Yanasse | 7 | 0 | 0 | 0 |
| 20 | Yanasse | 8 | 0 | 0 | 0 |
| 20 | Yanasse | 9 | 0 | 0 | 0 |
| 20 | Yanasse | 10 | 182 | 467 | 649 |
| 20 | Yanasse | 11 | 113 | 557 | 670 |
| 20 | Yanasse | 12 | 87 | 1016 | 1103 |
| 20 | Yanasse | 13 | 34 | 862 | 896 |
| 25 | Yanasse | 2 | 0 | 0 | 0 |
| 25 | Yanasse | 3 | 0 | 0 | 0 |
| 25 | Yanasse | 4 | 0 | 0 | 0 |
| 25 | Yanasse | 5 | 0 | 0 | 0 |
| 25 | Yanasse | 6 | 0 | 0 | 0 |
| 25 | Yanasse | 7 | 0 | 0 | 0 |
| 25 | Yanasse | 8 | 0 | 0 | 0 |
| 25 | Yanasse | 9 | 0 | 0 | 0 |
| 25 | Yanasse | 10 | 58 | 112 | 170 |
| 25 | Yanasse | 11 | 22 | 125 | 147 |
| 25 | Yanasse | 12 | 16 | 217 | 233 |
| 25 | Yanasse | 13 | 10 | 238 | 248 |
| 30 | Catanzaro | 2 | 0 | 0 | 0 |
| 30 | Catanzaro | 3 | 0 | 0 | 0 |
| 30 | Catanzaro | 4 | 0 | 0 | 0 |
| 30 | Catanzaro | 5 | 0 | 0 | 0 |
| 30 | Catanzaro | 6 | 0 | 0 | 0 |
| 30 | Catanzaro | 7 | 0 | 0 | 0 |
| 30 | Catanzaro | 8 | 0 | 0 | 0 |
| 30 | Catanzaro | 9 | 0 | 0 | 0 |
| 30 | Catanzaro | 10 | 7 | 148 | 155 |
| 30 | Catanzaro | 11 | 35 | 130 | 165 |
| 30 | Catanzaro | 12 | 8 | 233 | 241 |
| 30 | Catanzaro | 13 | 10 | 163 | 173 |
| 30 | Crama | 2 | 0 | 0 | 0 |
| 30 | Crama | 3 | 0 | 0 | 0 |
| 30 | Crama | 4 | 0 | 0 | 0 |
| 30 | Crama | 5 | 0 | 0 | 0 |
| 30 | Crama | 6 | 0 | 0 | 0 |
| 30 | Crama | 7 | 0 | 0 | 0 |
| 30 | Crama | 8 | 0 | 0 | 0 |
| 30 | Crama | 9 | 0 | 0 | 0 |
| 30 | Crama | 10 | 16 | 172 | 188 |
| 30 | Crama | 11 | 25 | 133 | 158 |
| 30 | Crama | 12 | 9 | 237 | 246 |
| 30 | Crama | 13 | 4 | 149 | 153 |
| 40 | Catanzaro | 2 | 0 | 0 | 0 |
| 40 | Catanzaro | 3 | 0 | 0 | 0 |
| 40 | Catanzaro | 4 | 0 | 0 | 0 |
| 40 | Catanzaro | 5 | 0 | 0 | 0 |
| 40 | Catanzaro | 6 | 0 | 0 | 0 |
| 40 | Catanzaro | 7 | 0 | 0 | 0 |
| 40 | Catanzaro | 8 | 0 | 0 | 0 |
| 40 | Catanzaro | 9 | 0 | 0 | 0 |
| 40 | Catanzaro | 10 | 1 | 32 | 33 |
| 40 | Catanzaro | 11 | 4 | 26 | 30 |
| 40 | Catanzaro | 12 | 0 | 20 | 20 |
| 40 | Catanzaro | 13 | 0 | 3 | 3 |
| 40 | Crama | 2 | 0 | 0 | 0 |
| 40 | Crama | 3 | 0 | 0 | 0 |
| 40 | Crama | 4 | 0 | 0 | 0 |
| 40 | Crama | 5 | 0 | 0 | 0 |
| 40 | Crama | 6 | 0 | 0 | 0 |
| 40 | Crama | 7 | 0 | 0 | 0 |
| 40 | Crama | 8 | 0 | 0 | 0 |
| 40 | Crama | 9 | 0 | 0 | 0 |
| 40 | Crama | 10 | 4 | 113 | 117 |
| 40 | Crama | 11 | 7 | 27 | 34 |
| 40 | Crama | 12 | 0 | 12 | 12 |
| 40 | Crama | 13 | 0 | 0 | 0 |
| 50 | Mecler | 2 | 0 | 0 | 0 |
| 50 | Mecler | 3 | 0 | 0 | 0 |
| 50 | Mecler | 4 | 0 | 0 | 0 |
| 50 | Mecler | 5 | 0 | 0 | 0 |
| 50 | Mecler | 6 | 0 | 0 | 0 |
| 50 | Mecler | 7 | 0 | 0 | 0 |
| 50 | Mecler | 8 | 0 | 0 | 0 |
| 50 | Mecler | 9 | 0 | 0 | 0 |
| 50 | Mecler | 10 | 5 | 0 | 5 |
| 50 | Mecler | 11 | 0 | 0 | 0 |
| 50 | Mecler | 12 | 0 | 0 | 0 |
| 50 | Mecler | 13 | 0 | 0 | 0 |
| 60 | Mecler | 2 | 0 | 0 | 0 |
| 60 | Mecler | 3 | 0 | 0 | 0 |
| 60 | Mecler | 4 | 0 | 0 | 0 |
| 60 | Mecler | 5 | 0 | 0 | 0 |
| 60 | Mecler | 6 | 0 | 0 | 0 |
| 60 | Mecler | 7 | 0 | 0 | 0 |
| 60 | Mecler | 8 | 0 | 0 | 0 |
| 60 | Mecler | 9 | 0 | 0 | 0 |
| 60 | Mecler | 10 | 0 | 10 | 10 |
| 60 | Mecler | 11 | 0 | 0 | 0 |
| 60 | Mecler | 12 | 0 | 0 | 0 |
| 60 | Mecler | 13 | 0 | 0 | 0 |
| 70 | Mecler | 2 | 0 | 0 | 0 |
| 70 | Mecler | 3 | 0 | 0 | 0 |
| 70 | Mecler | 4 | 0 | 0 | 0 |
| 70 | Mecler | 5 | 0 | 0 | 0 |
| 70 | Mecler | 6 | 0 | 0 | 0 |
| 70 | Mecler | 7 | 0 | 0 | 0 |
| 70 | Mecler | 8 | 0 | 0 | 0 |
| 70 | Mecler | 9 | 0 | 0 | 0 |
| 70 | Mecler | 10 | 0 | 0 | 0 |
| 70 | Mecler | 11 | 0 | 2 | 2 |
| 70 | Mecler | 12 | 0 | 3 | 3 |
| 70 | Mecler | 13 | 0 | 0 | 0 |

## Training and held-out partitions

| Frozen E11 split | Original IDs | States |
| --- | --- | --- |
| train | 472 | 27805 |
| validation | 102 | 5209 |
| test | 100 | 6359 |

The expanded training manifest references 26,162 states across 755 original IDs. These include 19,105 eligible original training states, 59 eligible targeted states and 6,998 balanced states from all invocations. The reserved-original and input-fingerprint overlap checks both returned zero.

Use `training_union_manifest.json` with its referenced complete JSONL sources, committed byte prefixes and canonical key lists. The frozen eligibility and extension evidence is in `parent_eligibility.json` and `training_extension_manifest.json`.

## Charged work and completion

Attempted 324 distinct parents and 5,574 states.

| r | Parents | Attempts | Complete | Censored | Rate | CPU s observed | Probe wall s | Discovery wall s | Complete per charged hour | Effective cap range s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 293 | 1190 | 1088 | 102 | 0.914 | 5886.470 | 8769.098 | 1880.881 | 367.775 | [8.492215800040867, 30.0] |
| 11 | 271 | 1042 | 1000 | 42 | 0.960 | 5255.722 | 6903.091 | 3180.618 | 357.011 | [2.9238075996981934, 45.0] |
| 12 | 322 | 1840 | 1775 | 65 | 0.965 | 20090.229 | 21474.302 | 5518.888 | 236.726 | [0.16649570007575676, 120.0] |
| 13 | 317 | 1502 | 1415 | 87 | 0.942 | 29474.126 | 28066.248 | 6339.046 | 148.059 | [0.20761390001280233, 180.0] |

Worker wall time includes timed-out probes. Discovery time is apportioned using the active snapshot quotas and their scheduling weights. Invocation-hour rates include all controller overhead. CPU coverage and lower-bound counts are in `summary.json`. Exact effective caps and outcomes are in `attempts.jsonl`. Waterline, bucket availability and share changes are in `scheduler.jsonl`.

Only completed candidate vectors enter training. Censored probes and any certified partial information are stored in `censored_labels.jsonl`. Q1 node differences compare continuations from saved states and do not measure full-solver speedups.
