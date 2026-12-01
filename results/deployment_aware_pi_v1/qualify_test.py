"""Freeze the validation-only threshold, repeat, and robustness decisions."""

from collections import defaultdict
import statistics

from audit import OUT, freeze, read, require, sha
from collection import ROSTERS
from evaluate import ARMS, PROTOCOL, TEST_GATE


def main():
    rows_path = OUT / "evaluation/validation/reconstructed.json"
    protocol = read(PROTOCOL)
    require(sha(rows_path) == protocol["rows_sha256"], "Frozen validation rows differ")
    roster = read(ROSTERS)["cohorts"]
    paired = defaultdict(list)
    for row in read(rows_path):
        if row["threshold"] == 4:
            paired[row["original"]].append(row)
    require(set(paired) == {row["instance_id"] for row in roster["validation"]}
            and all({row["config"] for row in rows} == set(ARMS[:-1]) for rows in paired.values()),
            "Incomplete validation reconstruction")
    wall = sorted(row["wall_seconds"] for rows in paired.values() for row in rows
                  if row["status"] == "PROVEN")
    require(wall, "Validation produced no final proofs for the repeat policy")
    short_cutoff = max(.05, min(.20, statistics.quantiles(wall, n=10, method="inclusive")[0]))
    absolute_tolerance = short_cutoff / 2.
    severe_cutoff = max(1.0, statistics.median(wall))
    difficult = sorted(roster["fresh_holdout"], key=lambda row: (-row["n_jobs"], row["family"], row["instance_id"]))
    # The same frozen threshold choices will be applied to both additional seeds.
    robustness = dict(cohorts={"frozen_e11": [row["instance_id"] for row in roster["frozen_e11"]],
                              "fresh_holdout": [row["instance_id"] for row in difficult[:12]]},
                      seeds=[43, 44], selection="complete E11 and the 12 largest fresh originals by metadata")
    freeze(TEST_GATE, dict(status="pass", thresholds_sha256=sha(PROTOCOL), rosters_sha256=sha(ROSTERS),
           repeat={"total_runs": 3, "short_proof_seconds": short_cutoff,
                   "regression_seconds": severe_cutoff, "regression_ratio": 2.,
                   "flag_proof_status_disagreements": True},
           material_tolerance={"absolute_seconds": absolute_tolerance, "relative": .10},
           robustness=robustness))
    print({arm: result["chosen"] for arm, result in protocol["selections"].items()})


if __name__ == "__main__":
    main()
