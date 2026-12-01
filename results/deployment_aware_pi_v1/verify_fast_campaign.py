"""Verify the optimized native entry point and parallel resource envelope."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import time

import psutil

from audit import OUT, freeze, read, require, sha
from collection import BUCKETS, CAPS, ROSTERS, Budget, final_result, parent_instance, stage, verify_vector
from campaign_resources import CampaignMemory
from fast_campaign import BASE, PARITY, REPLAY_MEMORY, WORKER


def main():
    output = OUT / "verification/optimized-collector"
    roster = {row["instance_id"]: row for row in read(ROSTERS)["cohorts"]["train"]}
    choices = defaultdict(list)
    for root in (BASE / "train", OUT / "verification/pilot-v1"):
        for path in root.glob("*/labels/*.json"):
            row = read(path)
            if row["label"]["status"] == "COMPLETE":
                choices[row["state"]["remaining_n"]].append((row["diagnostics"]["wall_seconds"], path))
    fixtures = []
    for r in BUCKETS:
        bounded = sorted(item for item in choices[r] if item[0] <= 20.)
        require(bounded, f"No exact parity fixture for r={r}")
        fixtures.extend(path for _, path in dict.fromkeys([bounded[0], bounded[-1]]))
    frozen = {path.relative_to(OUT).as_posix(): sha(path) for path in fixtures}
    freeze(output / "inputs.json", frozen)
    budget = Budget(time.monotonic(), 180.)
    workers = min(8, (int(psutil.virtual_memory().available * .72) - 1024**3) // REPLAY_MEMORY)
    require(workers >= 2, "Insufficient memory to verify worker containment")
    budget.campaign_memory = CampaignMemory(REPLAY_MEMORY * workers + 1024**3, workers=workers)

    def check(path):
        row = read(path)
        state = row["state"]
        r = state["remaining_n"]
        instance = parent_instance(roster[row["instance_id"]])
        request = dict(mode="evaluate_deployment", instance=instance, snapshot=state, vector_cap=CAPS[r])
        events, diag = stage(WORKER, request, output / "raw", CAPS[r], budget.work_deadline,
                             budget, memory=REPLAY_MEMORY)
        require(diag["memory_bytes"] == REPLAY_MEMORY, "Inconsistent parallel teacher memory")
        final = final_result(events, diag)
        verify_vector(final, state)
        require(all(final[field] == row["label"][field] for field in (
            "Q1", "Q1_min", "B_PI", "minimizing_jobs", "tie_count", "selected_job",
            "features", "feature_names")), "Optimized deployment teacher differs from the reference")
        return dict(r=r, original=row["instance_id"], sha256=sha(path), diagnostics=diag)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        rows = list(executor.map(check, fixtures))
    freeze(PARITY, dict(status="pass", worker_sha256=sha(WORKER), compared=rows, workers=workers))
    print(f"Verified {len(rows)} complete vectors across r=2–13 using up to {workers} workers")


if __name__ == "__main__":
    main()
