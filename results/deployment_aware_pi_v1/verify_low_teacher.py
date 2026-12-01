"""Compare low-r collector labels with the original online teacher entry."""

import json
from pathlib import Path
import subprocess

from audit import OUT, PI, freeze, read, require, sha
from collection import EXT, MEMO, ROSTERS


def main():
    pilot = OUT / "verification/pilot-v1"
    reference = OUT / f"verification/ssp_legacy_teacher_reference{EXT}"
    records = {row["instance_id"]: row for row in read(ROSTERS)["cohorts"]["train"]}
    verified = {}
    for path in sorted(pilot.glob("*/labels/*.json")):
        stored = read(path)
        r = stored["state"]["remaining_n"]
        if r >= 10 or r in verified or stored["label"]["status"] != "COMPLETE":
            continue
        parent = records[stored["instance_id"]]
        request = dict(stored["state"], seconds=30., memo_limit=MEMO,
                       instance=str(PI / parent["normalized_path"]))
        execution = subprocess.run([str(reference)], input=json.dumps(request), timeout=31.,
                                   check=True, text=True, capture_output=True)
        legacy = json.loads(execution.stdout)
        require(legacy["status"] == "COMPLETE" and all(
            legacy[field] == stored["label"][field] for field in (
                "Q1", "Q1_min", "B_PI", "minimizing_jobs", "tie_count", "selected_job", "features")),
            "Historical online teacher and collector differ")
        verified[r] = dict(original=parent["instance_id"], state_key=stored["state_key"], label_sha256=sha(path))
    require(set(verified) == set(range(2, 10)), "Incomplete low-r parity coverage")
    freeze(OUT / "verification/low-r-teacher-parity.json", dict(worker_sha256=sha(reference), states=verified))
    print("Historical online teacher and collector agreed in eight low-r buckets")


if __name__ == "__main__":
    main()
