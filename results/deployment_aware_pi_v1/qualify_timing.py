"""Compare isolated and concurrent single-thread solver measurements."""

from concurrent.futures import ThreadPoolExecutor
from os import cpu_count
from statistics import median
import time

import psutil

from audit import OUT, freeze, read, require
from collection import MEMORY
from evaluate import measured_stage, WORKER
from campaign_resources import CampaignMemory
from timing_safety import keep_awake


def main():
    folder = OUT / "verification/continuation-timing"
    if (folder / "qualification.json").exists():
        print(read(folder / "qualification.json")["decision"], flush=True)
        return
    available = psutil.virtual_memory().available
    physical = psutil.cpu_count(logical=False)
    count = min(physical or 1, int((available * .8 - 1024**3) // MEMORY))
    candidates = []
    for path in sorted((OUT / "evaluation/validation").glob("*/*.json")):
        if path.stem not in ("C0", "C1", "C2", "C3", "C4", "PE"):
            continue
        record = read(path)
        diag = record["diagnostics"]
        if record["native"]["status"] == "PROVEN" and .4 <= diag["wall_seconds"] <= 8:
            candidates.append((diag["wall_seconds"], path))
    candidates.sort()
    require(len(candidates) >= 6, "Insufficient timing pilot cases")
    sample = [candidates[int(i * (len(candidates) - 1) / 5)][1] for i in range(6)]
    jobs = []
    for path in sample:
        record = read(path)
        request = read(OUT / record["diagnostics"]["raw_dir"] / "request.json")
        jobs.append((path.parent.name, path.stem, request, record["cap"]))

    def run(job, label, memory):
        parent, arm, request, cap = job
        return measured_stage(request, folder / label / parent / arm, cap, WORKER, campaign_memory=memory)

    resources = dict(physical_cores=physical, logical_cores=cpu_count(),
                     ram_available_bytes=available, total_ram_bytes=psutil.virtual_memory().total,
                     cpu_percent=psutil.cpu_percent(.2), workers=1)
    with keep_awake():
        began = time.monotonic()
        isolated = [run(job, "isolated", None) for job in jobs]
        isolated_elapsed = time.monotonic() - began
        require(all(result["status"] == "PROVEN" for result, _ in isolated), "Isolated timing pilot did not reproduce proofs")
        if count < 2:
            freeze(folder / "qualification.json", dict(resources=resources, decision="isolated_insufficient_concurrent_headroom",
                   isolated=isolated, jobs=[(j[0], j[1]) for j in jobs]))
            return
        memory = CampaignMemory(count * MEMORY + 1024**3, workers=count)
        began = time.monotonic()
        with ThreadPoolExecutor(max_workers=count) as executor:
            concurrent = list(executor.map(lambda job: run(job, "concurrent", memory), jobs))
        concurrent_elapsed = time.monotonic() - began
    identical = all(all(a.get(key) == b.get(key) for key in ("status","optimal_objective","nodes"))
                    for (a, _), (b, _) in zip(isolated, concurrent))
    ratios = [b["wall_seconds"] / a["wall_seconds"] for (_, a), (_, b) in zip(isolated, concurrent)]
    material = all(abs(b["wall_seconds"] - a["wall_seconds"]) <= max(.1, .10*a["wall_seconds"])
                   for (_, a), (_, b) in zip(isolated, concurrent))
    # A small sample of proved cases can falsify equivalence, but cannot
    # establish equivalent behavior near the caps for the outstanding hard cases.
    reason = ("isolated_concurrent_distortion" if not identical or not material or abs(median(ratios)-1) > .05
              else "isolated_equivalence_unverified_for_cap_adjacent_runs")
    freeze(folder / "qualification.json", dict(resources=resources, tested_concurrency=count, decision=reason,
           cases=[(j[0], j[1]) for j in jobs], isolated=isolated, concurrent=concurrent,
           identical_proofs_objectives_nodes=identical, relative_concurrent_vs_isolated=ratios,
           isolated_wall_seconds=isolated_elapsed, concurrent_wall_seconds=concurrent_elapsed,
           throughput_multiplier=isolated_elapsed/concurrent_elapsed))
    print(reason, isolated_elapsed/concurrent_elapsed, ratios, flush=True)


if __name__ == "__main__":
    main()
