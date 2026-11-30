# PI checkpoint recovery

The original campaign stopped with `CONTROLLER_ERROR`. Its checkpoint cannot be resumed from the available evidence. The journal verification command exits 2 for this directory and can emit a completed-only copy using the trusted Git blob digest.

| Original working-tree file | SHA-256 |
| --- | --- |
| `PI-B&B/completed_labels.jsonl` | `f346751aa7d4f1b0f4d935bfe91a6a56d510230bce41aa48f73e7518f48140ad` |
| `PI-B&B/label_commit.json` | `998c090f3213669ac558996c2c54b51cf7f9f1c9958fd98fd91a2086dd3fad7c` |
| `PI-B&B/summary.json` | `56e65de972ce0037cedc1c2980b70bbc0dc55eb0d5127bbcfee735b076a4369e` |

The working JSONL contains 5,480,619 bytes and 858 CRLF endings. The committed offset is 5,479,761 and bisects a record in the working file. LF normalization yields exactly 5,479,761 bytes and matches the Git blob byte for byte at source revision `9b0d589432cb02e12d0d9f0d652c57b66c42feae`. Both LF copies have SHA-256 `2577b0dafe0e62caa26432b9833493a523f16ee830d92c334668bb12c35499be`.

The verifier checked 858 JSON objects for unique state IDs, valid job partitions and incumbent permutations, matching incumbent objectives from an independent magazine evaluator, complete positive candidate-cost vectors, minimum-cost labels and finite 31-dimensional feature rows. The checks did not recompute the historical teacher node counts.

The committed `attempts.jsonl`, `censored_labels.jsonl`, `scheduler.jsonl` and `snapshots.jsonl` are missing for this campaign. Checkpoint offsets and the recorded summary agree. Restoring the four original streams and matching their campaign provenance is required for resumability.

Run from the repository root with a new destination file.

```powershell
python -B 'PI-B&B/scripts/verify_pi_checkpoint.py' 'PI-B&B' --trusted-completed-sha256 2577b0dafe0e62caa26432b9833493a523f16ee830d92c334668bb12c35499be --completed-copy build/remediation/pi-completed-verified.jsonl
```

The original files stayed untouched. The standalone copy and structured findings are under `build/remediation/`. New commits record each journal's persisted prefix hash and offset. The writer flushes and fsyncs binary LF records before atomically replacing the ledger. It verifies every committed stream before trimming an uncommitted tail. The ledger directory is fsynced on POSIX. Windows uses atomic replace with bounded sharing-violation retries. Git attributes disable newline conversion for these byte-addressed streams.
