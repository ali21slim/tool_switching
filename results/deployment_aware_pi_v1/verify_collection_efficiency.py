"""Compare teacher implementations on already committed training states."""

import argparse
from collections import defaultdict
import random
from statistics import median
import time

import psutil

from audit import OUT, PI, freeze, read, require, sha
from collection import CAPS, MEMORY, ROSTERS, TARGETED, Budget, stage, verify_vector
from campaign_resources import CampaignMemory


def main(batch):
    source = OUT / "dataset/deployment_aware/train"
    output = OUT / "verification/collection-efficiency" / batch
    roster = {row["instance_id"]: row for row in read(ROSTERS)["cohorts"]["train"]}
    choices = defaultdict(list)
    for path in sorted(source.glob("*/labels/*.json")):
        row = read(path)
        r = row["state"]["remaining_n"]
        if r >= 10 and row["label"]["status"] == "COMPLETE":
            choices[r].append((row["diagnostics"]["wall_seconds"], path, row))
    selection = []
    for r in range(10, 14):
        candidates = sorted(choices[r], key=lambda item: (item[0], item[1]))
        eligible = [item for item in candidates if .12 <= item[0] <= 15.]
        require(eligible, f"No bounded timing fixture for r={r}")
        picks = {item[1]: item[0] for item in (eligible[len(eligible) // 4], eligible[-1])}
        selection.extend(dict(remaining=r, path=path.relative_to(OUT).as_posix(), sha256=sha(path),
                              original_seconds=seconds) for path, seconds in picks.items())
    freeze(output / "inputs.json", dict(worker_sha256=sha(TARGETED), selection=selection,
                                      concurrent_with_full_collection=True))
    rng = random.Random(42)
    budget = Budget(time.monotonic(), 600.)
    budget.campaign_memory = CampaignMemory(MEMORY + 1024**3, workers=1)
    results = []
    for fixture in selection:
        path = OUT / fixture["path"]
        require(sha(path) == fixture["sha256"], "Committed teacher input changed")
        saved = read(path)
        parent = roster[saved["instance_id"]]
        state = saved["state"]
        r = fixture["remaining"]
        request = dict(mode="evaluate", min_remaining=10, max_remaining=13,
                       instance=str(PI / parent["normalized_path"]), snapshot=state)
        order = ["legacy", "optimized"]
        rng.shuffle(order)
        measurements = {}
        for method in order:
            events, diagnostics = stage(TARGETED, dict(request, evaluator=method), output / "raw" / method,
                                        CAPS[r], budget.work_deadline, budget, native_time_field="seconds")
            final = next((event for event in reversed(events) if event.get("status") == "COMPLETE"), None)
            require(final is not None and not diagnostics["watchdog"], f"No complete {method} fixture")
            verify_vector(final, state)
            fields = ("Q1", "Q1_min", "B_PI", "minimizing_jobs", "tie_count", "selected_job",
                      "features", "feature_names")
            require(all(final[key] == saved["label"][key] for key in fields),
                    f"{method} changed a complete teacher vector")
            measurements[method] = dict(vector_seconds=final["probe_seconds"], **diagnostics)
        legacy, optimized = (measurements[method] for method in ("legacy", "optimized"))
        ratio = legacy["wall_seconds"] / optimized["wall_seconds"]
        results.append(dict(fixture=fixture, order=order, measurements=measurements, wall_speedup=ratio))
        print(f"r={r} {legacy['wall_seconds']:.3f}s / {optimized['wall_seconds']:.3f}s = {ratio:.2f}x",
              flush=True)
    freeze(output / "report.json", dict(all_vectors_match=True, samples=results,
           median_wall_speedup=median(row["wall_speedup"] for row in results),
           combined_wall_speedup=sum(row["measurements"]["legacy"]["wall_seconds"] for row in results)
               / sum(row["measurements"]["optimized"]["wall_seconds"] for row in results),
           memory_total=psutil.virtual_memory().total, memory_available=psutil.virtual_memory().available,
           logical_cpus=psutil.cpu_count()))


def censored():
    source = OUT / "dataset/deployment_aware/train"
    output = OUT / "verification/collection-efficiency/censored"
    roster = {row["instance_id"]: row for row in read(ROSTERS)["cohorts"]["train"]}
    inputs = output / "inputs.json"
    if not inputs.exists():
        ranked = defaultdict(list)
        for path in sorted(source.glob("*/labels/*.json")):
            row = read(path)
            r = row["state"]["remaining_n"]
            if r in (12, 13) and row["label"]["status"] == "CENSORED" and row["candidates"]:
                ranked[r].append((len(row["candidates"]), path))
        selection = []
        for r in (12, 13):
            ordered = sorted(ranked[r])
            require(len(ordered) >= 2, f"No tight-cap fixtures for r={r}")
            for _, path in (ordered[0], ordered[-1]):
                selection.append(dict(path=path.relative_to(OUT).as_posix(), sha256=sha(path)))
        freeze(inputs, dict(samples=selection, worker_sha256=sha(TARGETED)))
    frozen = read(inputs)
    require(frozen["worker_sha256"] == sha(TARGETED), "Censoring fixture worker changed")
    budget = Budget(time.monotonic(), 600.)
    budget.campaign_memory = CampaignMemory(MEMORY + 1024**3, workers=1)
    results = []
    for item in frozen["samples"]:
        path = OUT / item["path"]
        require(item["sha256"] == sha(path), "Committed censored record changed")
        row = read(path)
        state = row["state"]
        r = state["remaining_n"]
        usable = [{"job": value["job"], "Q1": value["Q1"]} for value in row["candidates"]]
        parent = roster[row["instance_id"]]
        request = dict(mode="evaluate", min_remaining=10, max_remaining=13, evaluator="optimized",
                       instance=str(PI / parent["normalized_path"]), snapshot=state)
        events, diagnostics = stage(TARGETED, request, output / "raw", CAPS[r], budget.work_deadline,
                                    budget, native_time_field="seconds")
        candidate_rows = [{"job": value["job"], "Q1": value["Q1"]} for value in events
                          if value.get("status") == "CANDIDATE_COMPLETE"]
        shared = min(len(usable), len(candidate_rows))
        require(shared > 0 and usable[:shared] == candidate_rows[:shared], "Older candidate prefix differs")
        final = next((event for event in reversed(events) if event.get("status") == "COMPLETE"), None)
        complete = final is not None and not diagnostics["watchdog"]
        if complete:
            verify_vector(final, state)
        results.append(dict(input=item, remaining=r, legacy_candidates=len(usable),
                            optimized_candidates=len(candidate_rows), shared_exact_candidates=shared,
                            optimized_complete=complete, legacy_seconds=row["diagnostics"]["wall_seconds"],
                            optimized=diagnostics))
        print(f"r={r} shared={shared} complete={complete} seconds={diagnostics['wall_seconds']:.3f}", flush=True)
    freeze(output / "report.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch", choices=("pilot", "censored"))
    batch = parser.parse_args().batch
    if batch == "censored":
        censored()
    else:
        main(batch)
